"""Wire the working parts together so the API, dashboard, and MCP server share one agent."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .action_log import ActionLog
from .agent import Agent, ToolRouter
from .approvals import ApprovalGate
from .auth import AuthStore
from .builtin import BuiltinTools
from .browser_tools import BrowserVideoTools
from .browsers import BrowserHub
from .config import (
    ACTION_LOG_PATH,
    APPROVALS_PATH,
    CONVERSATIONS_DIR,
    DATA_DIR,
    DEFAULT_MODEL,
    OUTBOX_DIR,
    POLICY_PATH,
    SIGNATURES_DIR,
    VAULT_PATH,
    WORKSPACE_DIR,
    ensure_dirs,
)
from .conversations import ConversationStore, MultiAI
from .events import EventBus
from .feature_tools import FeatureTools
from .flashdrive import FlashDrives
from .images import Images
from .mcp_host import McpHost
from .mcp_server import build_mcp_server
from .notices import Notifier, SmtpConfig
from .outbox import Outbox
from .pdfs import PdfTools
from .printing import Printer
from .signatures import Signatures
from .vault import Vault
from .sites import SiteHelpers
from .video import VideoMaker
from .gmail_drafts import GmailDrafts
from .github_pages import GitHubPages
from .watchlist import WatchList
from .trends import Trends
from .patents import PatentWatch
from .rewind import RewindLog
from .camera import Camera
from .live_chat import LiveChat
from .morning import MorningReport
from .round_c_tools import RoundCTools
from .jobs import JobBoard
from .phone_bridge import PhoneBridge
from .kraken_api import KrakenClient
from .grants import GrantFinder
from .round_d_tools import RoundDTools


@dataclass
class Runtime:
    agent: Agent
    outbox: Outbox
    auth: AuthStore
    events: EventBus
    action_log: ActionLog
    mcp_host: McpHost | None
    mcp_server: object
    notifier: Notifier
    vault: Vault
    conversations: MultiAI
    pdfs: PdfTools
    signatures: Signatures
    drives: FlashDrives
    printer: Printer
    browsers: BrowserHub
    video: VideoMaker
    images: Images
    gmail: GmailDrafts
    pages: GitHubPages
    watchlist: WatchList
    trends: Trends
    patents: PatentWatch
    rewind: RewindLog
    camera: Camera
    live_chat: LiveChat
    morning: MorningReport
    jobs: JobBoard
    phone: PhoneBridge
    kraken: KrakenClient
    grants: GrantFinder

    async def close(self) -> None:
        if self.mcp_host is not None:
            await self.mcp_host.close()


async def build_runtime(
    *,
    start_mcp: bool = True,
    mcp_host: McpHost | None = None,
    completer=None,
    second_completer=None,
    model: str | None = None,
    outbox: Outbox | None = None,
    auth: AuthStore | None = None,
    gate: ApprovalGate | None = None,
    action_log: ActionLog | None = None,
    notifier: Notifier | None = None,
    vault: Vault | None = None,
    workspace: Path | None = None,
    printer: Printer | None = None,
    drives: FlashDrives | None = None,
    browsers: BrowserHub | None = None,
) -> Runtime:
    ensure_dirs()
    workspace = (workspace or WORKSPACE_DIR).resolve()
    notifier = notifier or Notifier(SmtpConfig.from_env())
    if outbox is None:
        outbox = Outbox(OUTBOX_DIR, on_deliver=notifier.notify_outbox)
    elif outbox.on_deliver is None:
        outbox.on_deliver = notifier.notify_outbox
    events = EventBus()
    action_log = action_log or ActionLog(ACTION_LOG_PATH)
    auth = auth or AuthStore()
    if gate is None:
        gate = ApprovalGate(POLICY_PATH, APPROVALS_PATH, on_create=notifier.notify_approval)
    elif getattr(gate, "on_create", None) is None:
        gate.on_create = notifier.notify_approval
    chosen_model = model or DEFAULT_MODEL
    vault = vault or Vault(VAULT_PATH)
    vault.try_env_unlock()
    conv_dir = CONVERSATIONS_DIR if workspace == WORKSPACE_DIR else (workspace.parent / "conversations")
    conversations = MultiAI(ConversationStore(conv_dir), completer=second_completer or completer)
    printer = printer or Printer()
    pdfs = PdfTools(workspace, printer=printer)
    signatures = Signatures(
        workspace,
        SIGNATURES_DIR if workspace == WORKSPACE_DIR else workspace.parent / "signatures",
    )
    drives = drives or FlashDrives()
    import os
    profiles = DATA_DIR / "chrome-profiles" if workspace == WORKSPACE_DIR else workspace.parent / "chrome-profiles"
    headless = os.getenv("BROWSER_HEADLESS", "true").strip().lower() not in {"0", "false", "no", "off"}
    browsers = browsers or BrowserHub(profiles, headless=headless)
    sites = SiteHelpers(browsers)
    video = VideoMaker(workspace)
    images = Images(workspace, outbox)
    browser_tools = BrowserVideoTools(browsers, sites, video, workspace)
    data_root = DATA_DIR if workspace == WORKSPACE_DIR else workspace.parent
    rewind = RewindLog(data_root / "rewind")
    pdfs.rewind = rewind
    signatures.rewind = rewind
    video.rewind = rewind
    gmail = GmailDrafts(data_root)
    pages = GitHubPages(workspace)
    watchlist = WatchList(data_root / "watchlist.json")
    trends = Trends()
    patents = PatentWatch(data_root / "patents")
    camera = Camera(workspace)
    live_chat = LiveChat(data_root / "live-chat.jsonl")
    morning = MorningReport(outbox, gate, action_log, watchlist)
    c_tools = RoundCTools(gmail=gmail, pages=pages, watchlist=watchlist, trends=trends, patents=patents, rewind=rewind, camera=camera, live_chat=live_chat, morning=morning)
    jobs = JobBoard(data_root / "jobs.json")
    phone = PhoneBridge()
    kraken = KrakenClient()
    grants = GrantFinder(data_root / "grants.json")
    d_tools = RoundDTools(jobs=jobs, phone=phone, kraken=kraken, grants=grants, outbox=outbox)
    features = FeatureTools(

        conversations=conversations,
        vault=vault,
        pdfs=pdfs,
        signatures=signatures,
        drives=drives,
        printer=printer,
        images=images,
    )
    builtin = BuiltinTools(
        outbox,
        workspace=workspace,
        primary_model=chosen_model,
        completer=second_completer or completer,
        extras=[features, browser_tools, c_tools, d_tools],
    )
    host = mcp_host
    if host is None and start_mcp:
        host = McpHost()
        await host.start()
    router = ToolRouter(builtin, host)
    c_tools.router = router
    agent = Agent(
        router=router,
        gate=gate,
        action_log=action_log,
        events=events,
        completer=completer,
        model=chosen_model,
    )
    mcp_server = build_mcp_server(agent, outbox)
    return Runtime(
        agent=agent,
        outbox=outbox,
        auth=auth,
        events=events,
        action_log=action_log,
        mcp_host=host,
        mcp_server=mcp_server,
        notifier=notifier,
        vault=vault,
        conversations=conversations,
        pdfs=pdfs,
        signatures=signatures,
        drives=drives,
        printer=printer,
        browsers=browsers,
        video=video,
        images=images,
        gmail=gmail,
        pages=pages,
        watchlist=watchlist,
        trends=trends,
        patents=patents,
        rewind=rewind,
        camera=camera,
        live_chat=live_chat,
        morning=morning,
        jobs=jobs,
        phone=phone,
        kraken=kraken,
        grants=grants,
    )
