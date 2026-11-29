from fastapi import Depends, FastAPI, Response
from fastapi.exceptions import RequestValidationError

import yulyen_ai.core.system_checks as system_checks
from yulyen_ai.version import __version__

from .openai_compat import (
    OpenAIError,
    openai_error_handler,
    require_healthz_access,
    validation_error_handler,
)
from .openai_compat import router as openai_router
from .provider import AiApiProvider

# Global, swappable dependency:
_provider: AiApiProvider | None = None


def set_provider(p: AiApiProvider) -> None:
    global _provider
    _provider = p


def get_provider() -> AiApiProvider:
    global _provider
    if _provider is None:
        raise RuntimeError("AiApiProvider not set; call set_provider() first")
    return _provider


# Die OpenAPI-Version ist bewusst dieselbe wie die des Projekts (#74). Sie
# meint streng genommen die API-Fläche, nicht die App — aber ein fest
# eingetragener Literal daneben wäre eine Zahl, die nie mitwandert und trotzdem
# wie eine Aussage aussieht.
app = FastAPI(title="Yul Yen's AI Orchestra API", version=__version__)

# Der /v1-Router wird immer gemountet; ob er antwortet, entscheidet
# api.openai_compatible.enabled pro Request (#37). Eine Weiche an dieser Stelle
# wäre nur scheinbar wirksam — zum Import-Zeitpunkt dieses Moduls gibt es die
# Config-Singleton noch nicht.
app.include_router(openai_router)
# Eigene Handler, damit die Fehler-Bodies unter /v1 die OpenAI-Form haben:
# {"error": {...}} statt FastAPIs {"detail": ...}.
app.add_exception_handler(OpenAIError, openai_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)


@app.get("/health")
def health():
    # Cheap liveness probe: the process answers. Carries the version because
    # this endpoint needs no API key — without an artifact and without a tag,
    # "which build is running?" is otherwise unanswerable from the outside.
    return {"status": "ok", "version": __version__}


# Hinter demselben Schlüssel und Rate-Limit wie /v1 (#93): die Antwort nennt
# Modellnamen, Pfade und Config-Befunde, und jeder Aufruf fragt Ollama und
# Kiwix an. /health darüber bleibt offen — Liveness darf nicht am Schlüssel
# hängen. Ohne konfigurierten Schlüssel ändert sich nichts.
@app.get("/healthz", dependencies=[Depends(require_healthz_access)])
def healthz(response: Response):
    # Deep readiness probe: Ollama/model/spaCy/Kiwix/VRAM. 503 on a critical fail.
    from yulyen_ai.config.config_singleton import Config

    results = system_checks.run_checks(Config())
    status = system_checks.overall_status(results)
    if status == "error":
        response.status_code = 503
    return {
        "status": status,
        "version": __version__,
        "checks": [r.as_dict() for r in results],
    }


# Es gab bis 4.0 einen zweiten Frage-Weg, `POST /ask` (Frage + Persona rein,
# Antwort als JSON raus). `/v1/chat/completions` kann dasselbe, und die
# Doppelung hatte schon eine Lücke gerissen: der Schlüssel schützte nur /v1,
# /ask bot dieselbe Fähigkeit offen an (#93). Fragen gehen über HTTP nur noch
# über /v1 — ein neuer Frage-Endpunkt hier wäre wieder ein zweiter Weg.
