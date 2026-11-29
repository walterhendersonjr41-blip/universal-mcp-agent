"""Two persistent Chrome screens with tabs, saved sign-ins, and unpacked extensions."""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any, Protocol

log = logging.getLogger(__name__)

SCREENS = ("a", "b")


class TabInfo(dict):
    pass


class BrowserBackend(Protocol):
    async def start(self, screen: str, user_data_dir: Path, extensions: list[Path], headless: bool) -> str: ...
    async def stop(self, screen: str) -> str: ...
    def running(self, screen: str) -> bool: ...
    async def new_tab(self, screen: str, url: str | None = None) -> dict[str, Any]: ...
    async def list_tabs(self, screen: str) -> list[dict[str, Any]]: ...
    async def switch_tab(self, screen: str, index: int) -> dict[str, Any]: ...
    async def navigate(self, screen: str, url: str) -> dict[str, Any]: ...
    async def click(self, screen: str, selector: str) -> str: ...
    async def type_text(self, screen: str, selector: str, text: str, submit: bool = False) -> str: ...
    async def wait_for(self, screen: str, selector: str, timeout_ms: int = 8000) -> bool: ...
    async def content(self, screen: str, selector: str | None = None) -> str: ...
    async def url(self, screen: str) -> str: ...
    async def screenshot(self, screen: str, dest: Path) -> Path: ...


class BrowserHub:
    def __init__(self, profiles_dir: Path, backend: BrowserBackend | None = None, headless: bool = True) -> None:
        self.profiles_dir = profiles_dir
        self.profiles_dir.mkdir(parents=True, exist_ok=True)
        self.extensions_dir = self.profiles_dir / "extensions"
        self.extensions_dir.mkdir(parents=True, exist_ok=True)
        self.registry_path = self.profiles_dir / "extensions.json"
        self.headless = headless
        self.backend = backend or PlaywrightBackend()

    def profile_dir(self, screen: str) -> Path:
        screen = _screen(screen)
        path = self.profiles_dir / f"screen-{screen}"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def installed_extensions(self) -> list[dict[str, str]]:
        if not self.registry_path.is_file():
            return []
        try:
            return json.loads(self.registry_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []

    def install_extension(self, source: Path, name: str | None = None) -> str:
        source = source.resolve()
        if not source.is_dir():
            return "ERROR: provide an unpacked Chrome extension folder (with a manifest.json)."
        if not (source / "manifest.json").is_file():
            return f"ERROR: {source} has no manifest.json, so it is not an unpacked Chrome extension."
        label = name or source.name
        dest = self.extensions_dir / label
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(source, dest)
        registry = [item for item in self.installed_extensions() if item.get("name") != label]
        registry.append({"name": label, "path": str(dest)})
        self.registry_path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
        return (
            f"Installed unpacked extension '{label}' into the Chrome profile. "
            "Restart a screen for Chrome to load it. Saved sign-ins in the profile are kept."
        )

    def _extension_paths(self) -> list[Path]:
        paths = []
        for item in self.installed_extensions():
            path = Path(item["path"])
            if path.is_dir() and (path / "manifest.json").is_file():
                paths.append(path)
        return paths

    def status(self) -> dict[str, Any]:
        return {
            "screens": {
                screen: {
                    "running": self.backend.running(screen),
                    "profile": str(self.profile_dir(screen)),
                }
                for screen in SCREENS
            },
            "extensions": [item["name"] for item in self.installed_extensions()],
        }

    async def start(self, screen: str = "a") -> str:
        screen = _screen(screen)
        result = await self.backend.start(
            screen,
            self.profile_dir(screen),
            self._extension_paths(),
            self.headless,
        )
        return result

    async def stop(self, screen: str = "a") -> str:
        return await self.backend.stop(_screen(screen))

    async def new_tab(self, screen: str = "a", url: str | None = None) -> str:
        tab = await self.backend.new_tab(_screen(screen), url)
        return _tab_text(tab)

    async def list_tabs(self, screen: str = "a") -> str:
        tabs = await self.backend.list_tabs(_screen(screen))
        if not tabs:
            return f"Screen {screen} has no tabs (is it started?)."
        lines = [f"{i}. {tab.get('title') or '(no title)'} — {tab.get('url') or ''}" + (" (active)" if tab.get("active") else "") for i, tab in enumerate(tabs)]
        return "\n".join(lines)

    async def switch_tab(self, screen: str, index: int) -> str:
        tab = await self.backend.switch_tab(_screen(screen), index)
        return "Switched to tab: " + _tab_text(tab)

    async def navigate(self, url: str, screen: str = "a") -> str:
        tab = await self.backend.navigate(_screen(screen), url)
        return "Opened " + _tab_text(tab)

    async def click(self, selector: str, screen: str = "a") -> str:
        return await self.backend.click(_screen(screen), selector)

    async def type_text(self, selector: str, text: str, screen: str = "a", submit: bool = False) -> str:
        return await self.backend.type_text(_screen(screen), selector, text, submit=submit)

    async def wait_for(self, selector: str, screen: str = "a", timeout_ms: int = 8000) -> bool:
        return await self.backend.wait_for(_screen(screen), selector, timeout_ms)

    async def content(self, selector: str | None = None, screen: str = "a") -> str:
        return await self.backend.content(_screen(screen), selector)

    async def url(self, screen: str = "a") -> str:
        return await self.backend.url(_screen(screen))

    async def screenshot(self, dest: Path, screen: str = "a") -> str:
        path = await self.backend.screenshot(_screen(screen), dest)
        return f"Saved screenshot to {path}"


def _screen(name: str) -> str:
    name = (name or "a").strip().lower()
    if name in {"1", "screen-a", "left"}:
        name = "a"
    if name in {"2", "screen-b", "right"}:
        name = "b"
    if name not in SCREENS:
        raise ValueError("screen must be a or b")
    return name


def _tab_text(tab: dict[str, Any]) -> str:
    return f"{tab.get('title') or '(no title)'} ({tab.get('url') or 'about:blank'})"


class MemoryBackend:
    """An in-process fake used by tests. It still tracks two screens, tabs, and URLs."""

    def __init__(self) -> None:
        self.screens: dict[str, dict[str, Any]] = {}

    def running(self, screen: str) -> bool:
        return screen in self.screens

    async def start(self, screen: str, user_data_dir: Path, extensions: list[Path], headless: bool) -> str:
        self.screens[screen] = {
            "profile": str(user_data_dir),
            "extensions": [str(path) for path in extensions],
            "tabs": [{"url": "about:blank", "title": "New Tab", "content": ""}],
            "active": 0,
        }
        return f"Started screen {screen} with profile {user_data_dir}"

    async def stop(self, screen: str) -> str:
        self.screens.pop(screen, None)
        return f"Stopped screen {screen}"

    def _state(self, screen: str) -> dict[str, Any]:
        if screen not in self.screens:
            raise RuntimeError(f"screen {screen} is not running")
        return self.screens[screen]

    def _tab(self, screen: str) -> dict[str, Any]:
        state = self._state(screen)
        return state["tabs"][state["active"]]

    async def new_tab(self, screen: str, url: str | None = None) -> dict[str, Any]:
        state = self._state(screen)
        tab = {"url": url or "about:blank", "title": url or "New Tab", "content": ""}
        state["tabs"].append(tab)
        state["active"] = len(state["tabs"]) - 1
        return {**tab, "active": True, "index": state["active"]}

    async def list_tabs(self, screen: str) -> list[dict[str, Any]]:
        state = self._state(screen)
        rows = []
        for i, tab in enumerate(state["tabs"]):
            rows.append({**tab, "index": i, "active": i == state["active"]})
        return rows

    async def switch_tab(self, screen: str, index: int) -> dict[str, Any]:
        state = self._state(screen)
        if index < 0 or index >= len(state["tabs"]):
            raise RuntimeError(f"no tab {index} on screen {screen}")
        state["active"] = index
        tab = state["tabs"][index]
        return {**tab, "active": True, "index": index}

    async def navigate(self, screen: str, url: str) -> dict[str, Any]:
        tab = self._tab(screen)
        tab["url"] = url
        tab["title"] = url
        return {**tab, "active": True}

    async def click(self, screen: str, selector: str) -> str:
        self._tab(screen)
        return f"Clicked {selector}"

    async def type_text(self, screen: str, selector: str, text: str, submit: bool = False) -> str:
        tab = self._tab(screen)
        tab["content"] = text
        return f"Typed into {selector}" + (" and submitted" if submit else "")

    async def wait_for(self, screen: str, selector: str, timeout_ms: int = 8000) -> bool:
        return self.running(screen)

    async def content(self, screen: str, selector: str | None = None) -> str:
        return self._tab(screen).get("content") or ""

    async def url(self, screen: str) -> str:
        return self._tab(screen)["url"]

    async def screenshot(self, screen: str, dest: Path) -> Path:
        dest.write_bytes(b"")
        return dest


class PlaywrightBackend:
    def __init__(self) -> None:
        self._playwright = None
        self._contexts: dict[str, Any] = {}

    def running(self, screen: str) -> bool:
        return screen in self._contexts

    async def start(self, screen: str, user_data_dir: Path, extensions: list[Path], headless: bool) -> str:
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return "ERROR: Playwright is not installed. Run: pip install playwright"
        if screen in self._contexts:
            return f"Screen {screen} is already running."
        if self._playwright is None:
            self._playwright = await async_playwright().start()
        args = ["--disable-blink-features=AutomationControlled"]
        if extensions:
            joined = ",".join(str(path) for path in extensions)
            args.extend([f"--disable-extensions-except={joined}", f"--load-extension={joined}"])
        try:
            context = await self._playwright.chromium.launch_persistent_context(
                str(user_data_dir),
                channel="chrome",
                headless=headless,
                args=args,
                ignore_default_args=["--disable-extensions"] if extensions else None,
                viewport={"width": 1280, "height": 800},
            )
        except Exception as exc:  # noqa: BLE001
            return (
                f"ERROR: could not start Chrome for screen {screen}: {type(exc).__name__}: {exc}. "
                "Install Google Chrome or Chromium, and keep the profile folder writable."
            )
        self._contexts[screen] = context
        if not context.pages:
            await context.new_page()
        return f"Started screen {screen} using the persistent Chrome profile at {user_data_dir}."

    async def stop(self, screen: str) -> str:
        context = self._contexts.pop(screen, None)
        if context is None:
            return f"Screen {screen} was not running."
        await context.close()
        if not self._contexts and self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None
        return f"Stopped screen {screen}."

    def _context(self, screen: str):
        context = self._contexts.get(screen)
        if context is None:
            raise RuntimeError(f"screen {screen} is not running. Start it first.")
        return context

    def _page(self, screen: str):
        context = self._context(screen)
        pages = context.pages
        if not pages:
            raise RuntimeError(f"screen {screen} has no tabs")
        return pages[-1] if not getattr(context, "_active_page", None) else context._active_page  # noqa: SLF001

    def _set_active(self, screen: str, page) -> None:
        self._context(screen)._active_page = page  # noqa: SLF001

    async def _active(self, screen: str):
        context = self._context(screen)
        page = getattr(context, "_active_page", None)
        if page is None or page.is_closed():
            page = context.pages[-1]
            self._set_active(screen, page)
        return page

    async def new_tab(self, screen: str, url: str | None = None) -> dict[str, Any]:
        page = await self._context(screen).new_page()
        if url:
            await page.goto(url, wait_until="domcontentloaded")
        self._set_active(screen, page)
        return {"url": page.url, "title": await page.title(), "active": True}

    async def list_tabs(self, screen: str) -> list[dict[str, Any]]:
        context = self._context(screen)
        active = await self._active(screen)
        rows = []
        for i, page in enumerate(context.pages):
            rows.append({"index": i, "url": page.url, "title": await page.title(), "active": page is active})
        return rows

    async def switch_tab(self, screen: str, index: int) -> dict[str, Any]:
        pages = self._context(screen).pages
        if index < 0 or index >= len(pages):
            raise RuntimeError(f"no tab {index} on screen {screen}")
        page = pages[index]
        await page.bring_to_front()
        self._set_active(screen, page)
        return {"index": index, "url": page.url, "title": await page.title(), "active": True}

    async def navigate(self, screen: str, url: str) -> dict[str, Any]:
        page = await self._active(screen)
        await page.goto(url, wait_until="domcontentloaded")
        return {"url": page.url, "title": await page.title(), "active": True}

    async def click(self, screen: str, selector: str) -> str:
        page = await self._active(screen)
        locator = page.locator(selector).first
        if await locator.count() == 0:
            return f"ERROR: nothing on the page matched {selector}"
        await locator.click()
        return f"Clicked {selector}"

    async def type_text(self, screen: str, selector: str, text: str, submit: bool = False) -> str:
        page = await self._active(screen)
        locator = page.locator(selector).first
        if await locator.count() == 0:
            return f"ERROR: nothing on the page matched {selector}"
        await locator.fill(text)
        if submit:
            await locator.press("Enter")
        return f"Typed into {selector}"

    async def wait_for(self, screen: str, selector: str, timeout_ms: int = 8000) -> bool:
        page = await self._active(screen)
        try:
            await page.locator(selector).first.wait_for(state="visible", timeout=timeout_ms)
            return True
        except Exception:  # noqa: BLE001
            return False

    async def content(self, screen: str, selector: str | None = None) -> str:
        page = await self._active(screen)
        if selector:
            locator = page.locator(selector).first
            if await locator.count() == 0:
                return ""
            return (await locator.inner_text()).strip()
        return await page.inner_text("body")

    async def url(self, screen: str) -> str:
        page = await self._active(screen)
        return page.url

    async def screenshot(self, screen: str, dest: Path) -> Path:
        page = await self._active(screen)
        dest.parent.mkdir(parents=True, exist_ok=True)
        await page.screenshot(path=str(dest))
        return dest
