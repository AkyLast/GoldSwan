"""Todo erro HTTP sai como {"error": {"code": ..., "message": ...}}."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


PAYLOAD_TOO_LARGE = ("payload_too_large", "O corpo da requisição é grande demais.")


class ApiError(Exception):
    def __init__(
        self, status: int, code: str, message: str, extra: dict | None = None, headers: dict | None = None
    ):
        super().__init__(message)
        self.headers = headers
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra or {}  # campos a mais dentro de `error` (ex.: summary_hash do summary_changed)


def error_response(status: int, code: str, message: str, headers=None, extra: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, **(extra or {})}}, status, headers=headers)


def validation_message(errors: list[dict]) -> str:
    """Texto em português para um 422. Erros do corpo como um todo não têm um "campo" para citar."""
    kinds = {item["type"] for item in errors}
    if "json_invalid" in kinds:  # o corpo nem é JSON (o `loc` seria só a posição do erro, ex.: "0")
        return "O corpo da requisição não é um JSON válido."
    if any(item["loc"] == ("body",) for item in errors):
        if "missing" in kinds:
            return "O corpo da requisição é obrigatório."
        return "O corpo da requisição precisa ser um objeto JSON."
    fields = ", ".join(str(item["loc"][-1]) for item in errors)
    return f"Parâmetro inválido: {fields}."


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    def handle_api_error(_request: Request, error: ApiError):
        return error_response(error.status, error.code, error.message, error.headers, extra=error.extra)

    @app.exception_handler(RequestValidationError)
    def handle_validation(_request: Request, error: RequestValidationError):
        return error_response(422, "invalid_parameter", validation_message(error.errors()))

    @app.exception_handler(HTTPException)  # rota ou método inexistente
    def handle_http(_request: Request, error: HTTPException):
        known = {
            404: ("not_found", "Endereço não encontrado."),
            405: ("method_not_allowed", "Método não permitido."),
            413: PAYLOAD_TOO_LARGE,
        }
        code, message = known.get(error.status_code, ("internal_error", str(error.detail)))
        return error_response(error.status_code, code, message, error.headers)

    @app.exception_handler(Exception)
    def handle_unexpected(_request: Request, _error: Exception):
        return error_response(500, "internal_error", "Falha inesperada no servidor.")
