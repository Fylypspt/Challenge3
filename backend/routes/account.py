from fastapi import APIRouter, Depends, Request, Response

from core.auth import LoginForm, current_user, log_in, log_out

router = APIRouter(tags=["Account"])


@router.post("/login")
async def login(form: LoginForm, request: Request, response: Response):
    client_host = request.client.host if request.client else None
    return log_in(form, response, client_host)


@router.post("/logout")
async def logout(request: Request, response: Response):
    log_out(request, response)
    return {"logged_out": True}


@router.get("/me")
async def me(user: dict = Depends(current_user)):
    return user
