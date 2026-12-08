"""Todo erro HTTP sai como {"error": {"code": ..., "message": ...}}."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def error_response(status: int, code: str, message: str, headers=None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status, headers=headers)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    def handle_api_error(_request: Request, error: ApiError):
        return error_response(error.status, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    def handle_validation(_request: Request, error: RequestValidationError):
        fields = ", ".join(str(item["loc"][-1]) for item in error.errors())
        return error_response(422, "invalid_parameter", f"Parâmetro inválido: {fields}.")

    @app.exception_handler(HTTPException)  # rota ou método inexistente
    def handle_http(_request: Request, error: HTTPException):
        known = {
            404: ("not_found", "Endereço não encontrado."),
            405: ("method_not_allowed", "Método não permitido."),
        }
        code, message = known.get(error.status_code, ("internal_error", str(error.detail)))
        return error_response(error.status_code, code, message, error.headers)

    @app.exception_handler(Exception)
    def handle_unexpected(_request: Request, _error: Exception):
        return error_response(500, "internal_error", "Falha inesperada no servidor.")
