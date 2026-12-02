from fastapi import APIRouter, Depends, Response

from core.auth import LoginForm, current_user, log_in, log_out

router = APIRouter(tags=["Account"])


@router.post("/login")
async def login(form: LoginForm, response: Response):
    return log_in(form, response)


@router.post("/logout")
async def logout(response: Response):
    log_out(response)
    return {"logged_out": True}


@router.get("/me")
async def me(user: dict = Depends(current_user)):
    return user
