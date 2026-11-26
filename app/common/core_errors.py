"""Validation errors without submitted secrets."""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


async def request_validation_error_handler(request: Request, exc: RequestValidationError):
    errors = [{'type': error['type'], 'loc': list(error['loc']), 'msg': error['msg']} for error in exc.errors()]
    return JSONResponse(status_code=422, content={'detail': errors}, headers={'Cache-Control': 'no-store'})
