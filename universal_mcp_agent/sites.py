"""Helpers for YouTube, YouTube Music, TikTok, and Facebook/Marketplace.

Posting and uploads always go through the approval gate because of their tool names.
These helpers drive a real browser screen. If the owner is not signed in, they say so.
"""

from __future__ import annotations

from urllib.parse import quote_plus

from .browsers import BrowserHub


def _need_hub(hub: BrowserHub | None) -> BrowserHub:
    if hub is None:
        raise RuntimeError("the browser hub is not available")
    return hub


class SiteHelpers:
    def __init__(self, hub: BrowserHub | None) -> None:
        self.hub = hub

    async def _require_running(self, screen: str) -> str | None:
        hub = _need_hub(self.hub)
        if not hub.backend.running(screen):
            started = await hub.start(screen)
            if started.startswith("ERROR"):
                return started
        return None

    async def youtube_search(self, query: str, screen: str = "a") -> str:
        error = await self._require_running(screen)
        if error:
            return error
        url = "https://www.youtube.com/results?search_query=" + quote_plus(query)
        result = await self.hub.navigate(url, screen=screen)
        return f"{result}\nSearched YouTube for: {query}"

    async def youtube_play(self, query: str, screen: str = "a") -> str:
        found = await self.youtube_search(query, screen=screen)
        if found.startswith("ERROR"):
            return found
        # First result title link on the results page.
        clicked = await self.hub.click("a#video-title, ytd-video-renderer a#video-title-link", screen=screen)
        if clicked.startswith("ERROR"):
            return (
                f"{found}\nCould not open a video. If you are not signed in, or YouTube changed its layout, "
                f"open the result yourself. Details: {clicked}"
            )
        url = await self.hub.url(screen)
        return f"Tried to play the first YouTube result for '{query}'. Current page: {url}"

    async def youtube_upload(self, file_note: str, title: str, screen: str = "a") -> str:
        """This runs only after approval. It opens the upload page; the owner may still need to pick the file."""
        error = await self._require_running(screen)
        if error:
            return error
        result = await self.hub.navigate("https://www.youtube.com/upload", screen=screen)
        url = await self.hub.url(screen)
        if "accounts.google.com" in url or "ServiceLogin" in url:
            return (
                "Opened YouTube upload, but Chrome is on a sign-in page. "
                "Sign in once in this persistent profile, then try again. "
                f"Current page: {url}"
            )
        return (
            f"{result}\nThe upload page is open. File to attach: {file_note}. "
            f"Title to use: {title}. If the file picker is required, the owner needs to choose the file."
        )

    async def ytmusic_search(self, query: str, screen: str = "a") -> str:
        error = await self._require_running(screen)
        if error:
            return error
        url = "https://music.youtube.com/search?q=" + quote_plus(query)
        result = await self.hub.navigate(url, screen=screen)
        return f"{result}\nSearched YouTube Music for: {query}"

    async def ytmusic_play(self, query: str, screen: str = "a") -> str:
        found = await self.ytmusic_search(query, screen=screen)
        if found.startswith("ERROR"):
            return found
        clicked = await self.hub.click(
            "ytmusic-responsive-list-item-renderer a, ytmusic-card-shelf-renderer a",
            screen=screen,
        )
        if clicked.startswith("ERROR"):
            return (
                f"{found}\nCould not start playback automatically. You may need to sign in, "
                f"or click the first result. Details: {clicked}"
            )
        return f"Tried to play the first YouTube Music result for '{query}'. Current page: {await self.hub.url(screen)}"

    async def tiktok_search(self, query: str, screen: str = "a") -> str:
        error = await self._require_running(screen)
        if error:
            return error
        url = "https://www.tiktok.com/search?q=" + quote_plus(query)
        return await self.hub.navigate(url, screen=screen)

    async def tiktok_post(self, text: str, screen: str = "a") -> str:
        error = await self._require_running(screen)
        if error:
            return error
        await self.hub.navigate("https://www.tiktok.com/tiktokstudio/upload", screen=screen)
        url = await self.hub.url(screen)
        if "login" in url.lower():
            return f"Opened TikTok upload, but a login page is showing ({url}). Sign in in this profile first."
        typed = await self.hub.type_text(
            "div[contenteditable='true'], textarea",
            text,
            screen=screen,
        )
        if typed.startswith("ERROR"):
            return (
                f"The TikTok studio page is open ({url}), but the caption box was not found. "
                "The site layout may have changed, or a file still needs to be chosen."
            )
        posted = await self.hub.click("button:has-text('Post'), button[data-e2e='post_video_button']", screen=screen)
        if posted.startswith("ERROR"):
            return f"Caption was filled, but the Post button was not found. Current page: {url}. Nothing was published."
        return f"Clicked Post on TikTok after filling the caption. Confirm on the page that it actually published. {url}"

    async def facebook_open(self, screen: str = "a") -> str:
        error = await self._require_running(screen)
        if error:
            return error
        result = await self.hub.navigate("https://www.facebook.com/", screen=screen)
        url = await self.hub.url(screen)
        if "login" in url.lower():
            return f"Opened Facebook, but a login page is showing ({url}). Sign in once in this persistent profile."
        return result

    async def facebook_marketplace_search(self, query: str, screen: str = "a") -> str:
        error = await self._require_running(screen)
        if error:
            return error
        url = "https://www.facebook.com/marketplace/search/?query=" + quote_plus(query)
        result = await self.hub.navigate(url, screen=screen)
        current = await self.hub.url(screen)
        if "login" in current.lower():
            return f"Tried Marketplace search, but Facebook asked for a sign-in ({current})."
        return f"{result}\nSearched Marketplace for: {query}"

    async def facebook_post(self, text: str, screen: str = "a") -> str:
        opened = await self.facebook_open(screen)
        if "login" in opened.lower():
            return opened
        # Open the composer, then fill it, then Post.
        await self.hub.click("div[role='button'][aria-label*='Create'], span:has-text('What\\'s on your mind')", screen=screen)
        typed = await self.hub.type_text("div[role='textbox'][contenteditable='true']", text, screen=screen)
        if typed.startswith("ERROR"):
            return (
                "Facebook is open, but the composer text box was not found. "
                "Nothing was posted. Sign in, or the layout may have changed."
            )
        posted = await self.hub.click("div[role='button'][aria-label='Post'], div[aria-label='Post']", screen=screen)
        if posted.startswith("ERROR"):
            return "The post text was entered, but the Post button was not found. Nothing was published."
        return "Clicked Facebook's Post button. Confirm on the page that the post actually appeared."
