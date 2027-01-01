# launch.py

# General imports
import argparse
import logging
import os
import platform
import socket
import sys
import threading
import time
from datetime import datetime
from typing import NoReturn

from yaml import YAMLError

# Core and configuration
from yulyen_ai.auth.provider import AuthConfigError
from yulyen_ai.config.config_singleton import Config

# Logging setup
from yulyen_ai.config.logging_setup import init_logging
from yulyen_ai.config.personas import resolve_persona_files
from yulyen_ai.core.utils import ensure_dir_exists, wiki_mode_enabled
from yulyen_ai.paths import ENSEMBLES_DIR
from yulyen_ai.version import __version__
from yulyen_ai.wiki.kiwix_autostart import (
    ensure_kiwix_running_if_offlinemode_and_autostart,
)

# NOTE: the heavy AppFactory import (→ gradio) and uvicorn are deferred into the
# functions that need them, so light commands like `--doctor` stay importable
# even when the UI/web stack is missing or broken.

_ENSEMBLES_DIR = ENSEMBLES_DIR


def main():

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "-c",
        "--config",
        dest="config",
        help="Path to the YAML configuration file; defaults to ./config.yaml if not specified.",
    )
    parser.add_argument(
        "-e",
        "--ensemble",
        dest="ensemble",
        help="Name of the persona ensemble to load.",
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="Run preflight system checks (Ollama/model/spaCy/Kiwix/VRAM) and exit.",
    )
    parser.add_argument(
        "--list-ensembles",
        action="store_true",
        dest="list_ensembles",
        help="List the bundled persona ensembles (name for -e, personas, locales) and exit.",
    )
    # Ohne Paket und ohne Artefakt ist der laufende Stand sonst nicht
    # feststellbar — und das ist die erste Frage bei jeder Fehlermeldung (#74).
    parser.add_argument(
        "--version",
        action="version",
        version=f"Yul Yen's AI Orchestra {__version__}",
    )
    args = parser.parse_args()

    if args.doctor:
        sys.exit(_run_doctor(args.config, args.ensemble))

    if args.list_ensembles:
        sys.exit(_list_ensembles())

    config_path = os.path.abspath(args.config or "config.yaml")
    cfg = _load_config_for_cli(config_path)  # load once

    # -e wins; an `ensemble:` key in config.yaml is the documented fallback.
    cfg.ensemble = args.ensemble or getattr(cfg, "ensemble", None)
    if not cfg.ensemble:
        parser.error(
            "Missing required parameter: --ensemble / -e. If you are not sure, use 'python -m yulyen_ai -e classic'"
        )

    # Ein Update kann ein Beispiel-Ensemble streichen — das ist ein Satz wert,
    # keinen Stacktrace aus dem Bau der Oberfläche.
    try:
        resolve_persona_files()
    except FileNotFoundError as exc:
        parser.error(
            f"{exc} 'python -m yulyen_ai --list-ensembles' shows what is there; "
            "choose one with -e or 'ensemble:' in the config."
        )

    # 1) Initialize logging first
    ensure_dir_exists(cfg.logging["dir"])
    logfile = os.path.join(
        cfg.logging["dir"], f"yulyen_ai_{datetime.now().strftime('%Y-%m-%d_%H-%M')}.log"
    )
    to_console = cfg.logging["to_console"] == "true" or (
        cfg.logging["to_console"] == "auto" and cfg.ui["type"] != "terminal"
    )
    init_logging(
        loglevel=str(cfg.logging["level"]),
        logfile=logfile,
        to_console=to_console,
    )
    logging.info(f"Using configuration file: {config_path}")
    logging.info("BOOT OK – Logging initialised and active.")
    logging.info(f"Python exe: {sys.executable}  version: {platform.python_version()}")
    cfg.log_problems()

    # Optional: set httpx/urllib3 to WARNING for extra safety
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    # 2) Start the wiki proxy only if the mode is active
    wiki_mode = cfg.wiki["mode"]
    if wiki_mode_enabled(wiki_mode):
        start_wiki_proxy_thread()
        # New: start the offline wiki if requested
        try:
            ok = ensure_kiwix_running_if_offlinemode_and_autostart(cfg)
            if not ok:
                logging.warning(
                    "Offline-Wiki autostart requested but not available. Continuing without it."
                )
        except Exception as e:
            logging.error(f"Unexpected error during kiwix autostart. Continuing. {e}")

    # 3) Build objects (Factory) without starting them
    from yulyen_ai.core.factory import AppFactory

    factory = AppFactory()

    # 3b) Warm up the model in the background so the first question hits a
    # loaded model; the daemon thread never blocks or breaks startup.
    if bool(cfg.core.get("warm_up", False)):
        threading.Thread(
            target=factory.warm_up_model, name="ModelWarmUp", daemon=True
        ).start()

    # Denkende Personas (#106): eine absehbare Abweisung durch Ollama gleich
    # beim Start melden, mit Persona und Modell — nicht erst im Chat. Ohne
    # `think: true` stellt der Thread keine einzige Anfrage.
    from yulyen_ai.core.system_checks import log_think_checks

    threading.Thread(
        target=log_think_checks, args=(cfg,), name="ThinkCheck", daemon=True
    ).start()

    # RSS-Cache im Hintergrund füllen (#73). Bewusst hier und nicht in der
    # Factory: ein Test oder ein `--doctor`-Lauf baut die Factory auch, soll
    # aber nie ins Netz greifen. Der erste Lauf passiert sofort, danach im
    # konfigurierten Takt — und ein Chat-Turn wartet nie darauf.
    factory.get_rss_cache().start()

    # Schon der Bau der WebUI fragt nach der Anmeldung — ein unbekannter
    # `ui.web.auth.provider` bricht deshalb hier ab (#89), nicht erst beim
    # Start des Servers.
    try:
        ui = factory.get_ui()
    except AuthConfigError as exc:
        _exit_for_unusable_auth(exc)
    api_provider = factory.get_api_provider()
    email_cfg = getattr(cfg, "email_adapter", {})
    email_provider = (
        factory.get_one_shot_provider() if _email_adapter_enabled(email_cfg) else None
    )

    logging.info(
        f"ui.type={cfg.ui['type']} wiki.mode={wiki_mode} snippet_limit={cfg.wiki['snippet_limit']}"
    )

    # 4) Optionally start the API
    if api_provider:
        start_api_in_background(cfg.api, api_provider)

    # 4b) Optionally start the persona e-mail adapter
    start_email_adapter_in_background(email_cfg, email_provider)

    # 5) Start the UI or block if API-only
    if cfg.ui["type"] is None:
        print("[Yul Yens AI] API is running. UI is disabled (ui.type = null).")
        threading.Event().wait()
        return
    else:
        try:
            ui.launch()  # Terminal UI or Web UI
        except AuthConfigError as exc:
            _exit_for_unusable_auth(exc)


def _exit_for_unusable_auth(exc: Exception) -> NoReturn:
    """Eine konfigurierte, aber unbenutzbare Anmeldung beendet den Start.

    Das ist ein Konfigurationsfehler, kein Absturz — also lesbar melden statt
    einen Stacktrace zu zeigen. Zwei Stellen landen hier: der Bau der WebUI
    (unbekannter Provider, #89) und ihr Start (`local` ohne auflösbaren Nutzer).
    """
    print(f"[Yul Yens AI] Anmeldung nicht benutzbar: {exc}", file=sys.stderr)
    logging.error("[AUTH] Start abgebrochen: %s", exc)
    sys.exit(4)


def _load_config_for_cli(config_path: str | None) -> "Config":
    """Load the config once, or exit with a readable message (2: I/O, 3: YAML).

    The one way in for the app start and `--doctor`, so the message and the
    exit code cannot drift apart between them.
    """
    resolved = os.path.abspath(config_path or "config.yaml")
    try:
        return Config(path=resolved)
    except OSError as exc:
        # Name the file that actually failed — not necessarily config.yaml.
        location = os.path.abspath(getattr(exc, "filename", None) or resolved)
        details = exc.strerror or str(exc)
        print(
            f"[Yul Yens AI] Critical error: Configuration file '{location}' "
            f"could not be loaded ({details}). "
            "Please check the path and access permissions.",
            file=sys.stderr,
        )
        sys.exit(2)
    except YAMLError as exc:
        print(
            f"[Yul Yens AI] Critical error: Configuration file '{resolved}' "
            f"contains invalid YAML ({exc}). Please fix the file.",
            file=sys.stderr,
        )
        sys.exit(3)


def _run_doctor(config_path: str | None, ensemble: str | None = None) -> int:
    """Run system preflight checks, print a report, return a process exit code.

    `-e` counts here as it does for the start: without it the doctor would
    check `core.model_name` although the ensemble brings its own model.
    """
    from colorama import Fore, Style
    from colorama import init as colorama_init

    from yulyen_ai.core.system_checks import overall_status, run_checks

    colorama_init()
    # Redirected stdout falls back to cp1252 on Windows and would crash on ✓/✗.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    cfg = _load_config_for_cli(config_path)
    if ensemble:
        cfg.ensemble = ensemble
    results = run_checks(cfg)

    symbols = {
        ("critical", False): (f"{Fore.RED}✗{Style.RESET_ALL}", "FAIL"),
        ("warning", False): (f"{Fore.YELLOW}!{Style.RESET_ALL}", "WARN"),
        ("info", False): (f"{Fore.YELLOW}!{Style.RESET_ALL}", "WARN"),
    }
    ok_symbol = (f"{Fore.GREEN}✓{Style.RESET_ALL}", "OK")

    # Die Version gehört in die Kopfzeile, weil der Doktor das ist, was jemand
    # laufen lässt, bevor er einen Fehler meldet (#74).
    print(f"\n{Style.BRIGHT}Yul Yen — Setup-Doktor{Style.RESET_ALL}  v{__version__}")
    print("-" * 48)
    for r in results:
        mark, label = ok_symbol if r.ok else symbols[(r.severity, False)]
        print(f"  {mark} {label:5} {r.name:14} {r.detail}")
    print("-" * 48)

    status = overall_status(results)
    status_color = {
        "ok": Fore.GREEN,
        "degraded": Fore.YELLOW,
        "error": Fore.RED,
    }.get(status, "")
    print(f"  Status: {status_color}{status.upper()}{Style.RESET_ALL}\n")

    return 1 if status == "error" else 0


def _list_ensembles() -> int:
    """List bundled persona ensembles, print a report, return a process exit code."""
    import yaml

    # Redirected stdout falls back to cp1252 on Windows and would crash on the dash.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    print("\nYul Yen — Verfügbare Ensembles")
    print("-" * 48)

    found = 0
    for base_file in sorted(_ENSEMBLES_DIR.glob("**/personas_base.yaml")):
        ensemble_dir = base_file.parent
        # The name is the path fragment that -e expects; always forward slashes,
        # because it also ends up in the web UI's avatar URLs.
        name = ensemble_dir.relative_to(_ENSEMBLES_DIR).as_posix()
        try:
            data = yaml.safe_load(base_file.read_text(encoding="utf-8")) or {}
            personas = data.get("personas") or {}
        except (OSError, YAMLError) as exc:
            print(f"  {name}\n      (übersprungen: {exc})")
            continue

        labels = []
        for entry in personas:
            entry = entry or {}
            persona_name = str(entry.get("name") or "?")
            featured = (entry.get("defaults") or {}).get("featured")
            labels.append(f"{persona_name} (featured)" if featured else persona_name)

        locales = sorted(
            path.name
            for path in (ensemble_dir / "locales").glob("*")
            if (path / "personas.yaml").is_file()
        )

        print(f"  {name}")
        print(f"      Personas: {', '.join(labels) or '—'}")
        print(f"      Sprachen: {', '.join(locales) or '—'}")
        found += 1

    print("-" * 48)
    if not found:
        print(f"  Keine Ensembles gefunden unter {_ENSEMBLES_DIR}.\n")
        return 1

    print("  Start:  python -m yulyen_ai -e <name>")
    print("  z. B.:  python -m yulyen_ai -e examples/coding_team\n")
    return 0


def _email_adapter_enabled(email_cfg) -> bool:
    if not isinstance(email_cfg, dict):
        return False
    value = email_cfg.get("enabled", False)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def start_email_adapter_in_background(email_cfg, provider):
    """Starts the optional IMAP/SMTP persona adapter in a daemon thread."""
    if provider is None:
        return None
    from yulyen_ai.email_adapter import start_email_adapter

    try:
        return start_email_adapter(_with_localized_quotes(email_cfg), provider)
    except Exception as exc:
        logging.error("Could not start e-mail adapter: %s", exc)
        logging.debug("E-mail adapter startup failed.", exc_info=True)
        return None


def _with_localized_quotes(email_cfg):
    """Injects the locale's reply-quote attribution templates into the adapter
    config so the quoted original mail follows the project language."""
    try:
        texts = Config().texts
        quote = {
            "attribution": texts["email_quote_attribution"],
            "attribution_no_date": texts["email_quote_attribution_no_date"],
        }
    except Exception:
        logging.debug("No localized quote templates; using defaults.", exc_info=True)
        return email_cfg

    merged = dict(email_cfg or {})
    merged["quote"] = {**merged.get("quote", {}), **quote}
    return merged


def start_api_in_background(api_cfg, provider):
    """
    Starts Uvicorn in a daemon thread.
    """
    import uvicorn

    from yulyen_ai.api.app import app, set_provider

    set_provider(provider)
    host = api_cfg["host"]
    port = int(api_cfg["port"])

    def _run():
        uvicorn.run(
            app, host=host, port=port, log_level="warning"
        )  # info-level logs disrupt the terminal UI

    t = threading.Thread(target=_run, name="LeahAPI", daemon=True)
    t.start()
    return t


def _wait_for_port(host: str, port: int, timeout: float = 5.0) -> bool:
    """Briefly waits for a TCP port to become reachable (best effort)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def start_wiki_proxy_thread() -> threading.Thread | None:
    proxy_port = int(Config().wiki["proxy_port"])

    # Already running? (e.g. started manually)
    if _wait_for_port("127.0.0.1", proxy_port, timeout=0.2):
        logging.info(
            f"Wiki proxy already seems to be running (port {proxy_port} is reachable)."
        )
        return None

    # Start in the same process as a thread (the proxy reads its config lazily on first request)
    import yulyen_ai.wiki.wikipedia_proxy as wiki_proxy

    t = threading.Thread(target=wiki_proxy.run, name="WikiProxy", daemon=True)
    t.start()

    # Briefly wait for readiness (best effort)
    if _wait_for_port("127.0.0.1", proxy_port, timeout=3.0):
        logging.info(f"Wiki proxy started in thread (port {proxy_port}).")
    else:
        logging.warning(f"Wiki proxy (port {proxy_port}) still unreachable after 3s.")

    return t
