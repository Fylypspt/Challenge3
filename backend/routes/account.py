from fastapi import APIRouter, Depends, Request, Response

from core.auth import LoginForm, current_user, log_in, log_out
from core.network import is_local_network

router = APIRouter(tags=["Account"])


def with_network(user: dict, request: Request) -> dict:
    """The dashboard uses is_local_network to show if wake up works on this screen."""
    return {**user, "is_local_network": is_local_network(request.client.host if request.client else None)}


@router.post("/login")
async def login(form: LoginForm, request: Request, response: Response):
    return with_network(log_in(form, response), request)


@router.post("/logout")
async def logout(response: Response):
    log_out(response)
    return {"logged_out": True}


@router.get("/me")
async def me(request: Request, user: dict = Depends(current_user)):
    return with_network(user, request)
