"""Passport's HTTP endpoints, registered with `Passport.routes()` from a routes file or provider.

    GET    /oauth/authorize             the approval page (auth middleware)
    POST   /oauth/authorize             approve
    DELETE /oauth/authorize             deny
    POST   /oauth/token                 every grant
    GET    /oauth/tokens                the user's tokens
    DELETE /oauth/tokens/{tokenId}      revoke one
    GET    /oauth/clients               the user's clients
    POST   /oauth/clients               create one (name, redirect)
    DELETE /oauth/clients/{clientId}    revoke one
    POST   /oauth/personal-access-tokens  create one (name, scopes)
    GET    /oauth/scopes
"""

from __future__ import annotations

import html
from typing import Any

from piravel_auth import OAuthError, Passport
from piravel_auth.passport import ClientRepository, OAuthAccessToken

from piravel.auth import currentAuth
from piravel.foundation.context import context
from piravel.http.response import redirect, response


def registerPassportRoutes(prefix: str = "oauth", middleware: str = "web", authMiddleware: str = "auth") -> None:
    from piravel.routing import Route

    controller = PassportController
    with Route.prefix(prefix).middleware(middleware).name("passport.").group():
        Route.post("/token", [controller, "issueToken"]).name("token").withoutMiddleware("csrf")
        Route.get("/scopes", [controller, "scopes"]).name("scopes")
        with Route.middleware(authMiddleware).group():
            Route.get("/authorize", [controller, "authorize"]).name("authorizations.authorize")
            Route.post("/authorize", [controller, "approve"]).name("authorizations.approve")
            Route.delete("/authorize", [controller, "deny"]).name("authorizations.deny")
            Route.get("/tokens", [controller, "tokens"]).name("tokens.index")
            Route.delete("/tokens/{tokenId}", [controller, "revokeToken"]).name("tokens.destroy")
            Route.get("/clients", [controller, "clients"]).name("clients.index")
            Route.post("/clients", [controller, "createClient"]).name("clients.store")
            Route.delete("/clients/{clientId}", [controller, "revokeClient"]).name("clients.destroy")
            Route.post("/personal-access-tokens", [controller, "createPersonalAccessToken"]).name("personal.tokens.store")


Passport.routes = staticmethod(registerPassportRoutes)  # type: ignore[attr-defined]


class PassportController:
    approveView = "vendor.passport.authorize"

    def issueToken(this, request):
        try:
            return response().json(Passport.server().respondToAccessTokenRequest(request),
                                   headers={"Cache-Control": "no-store", "Pragma": "no-cache"})
        except OAuthError as refused:
            return response().json(refused.toDict(), refused.status)

    def scopes(this):
        return [{"id": name, "description": description} for name, description in Passport.scopes.items()]

    def authorize(this, request):
        try:
            authorization = Passport.server().validateAuthorizationRequest(request)
        except OAuthError as refused:
            return response().json(refused.toDict(), refused.status)
        session = context().get("session")
        if session is not None:
            session.put("passport.authRequest", request.query())
        from piravel.view import viewExists, view

        data = {"client": authorization.client, "scopes": [{"id": name, "description": Passport.scopes.get(name, name)} for name in authorization.scopes],
                "request": request, "authToken": session.token() if session else ""}
        if viewExists(this.approveView):
            return view(this.approveView, data)
        return _defaultApprovePage(authorization, data["scopes"], data["authToken"])

    def approve(this, request):
        authorization = this._pendingAuthorization(request)
        return redirect(Passport.server().approveAuthorization(authorization, currentAuth().authenticate()))

    def deny(this, request):
        authorization = this._pendingAuthorization(request)
        return redirect(Passport.server().denyAuthorization(authorization))

    def _pendingAuthorization(this, request):
        session = context().get("session")
        query = (session.pull("passport.authRequest") if session else None) or request.query()
        return Passport.server().validateAuthorizationRequest(query)

    def tokens(this):
        user = currentAuth().authenticate()
        rows = OAuthAccessToken.query().where("user_id", user.getAuthIdentifier()).where("revoked", False).get()
        return [token.toDict() for token in rows]

    def revokeToken(this, tokenId: str):
        user = currentAuth().authenticate()
        token = OAuthAccessToken.find(tokenId)
        if token is None or str(token.user_id) != str(user.getAuthIdentifier()):
            return response().json({"message": "Not found"}, 404)
        Passport.server().revokeToken(tokenId)
        return response().noContent()

    def clients(this):
        user = currentAuth().authenticate()
        from piravel_auth.passport import OAuthClient

        return [client.toDict() for client in OAuthClient.query().where("user_id", user.getAuthIdentifier()).where("revoked", False).get()]

    def createClient(this, request):
        user = currentAuth().authenticate()
        name, redirectUri = request.input("name"), request.input("redirect")
        if not name or not redirectUri:
            return response().json({"message": "name and redirect are required."}, 422)
        client, secret = ClientRepository().create(user.getAuthIdentifier(), name, redirectUri,
                                                   confidential=not request.boolean("public"))
        data = client.toDict()
        data["secret"] = secret
        return response().json(data, 201)

    def revokeClient(this, clientId: str):
        user = currentAuth().authenticate()
        from piravel_auth.passport import OAuthClient

        client = OAuthClient.find(clientId)
        if client is None or str(client.user_id) != str(user.getAuthIdentifier()):
            return response().json({"message": "Not found"}, 404)
        ClientRepository().revoke(clientId)
        return response().noContent()

    def createPersonalAccessToken(this, request):
        user = currentAuth().authenticate()
        name = request.input("name")
        if not name:
            return response().json({"message": "name is required."}, 422)
        scopes = request.input("scopes") or []
        if isinstance(scopes, str):
            scopes = scopes.replace(",", " ").split()
        try:
            result = Passport.server().createPersonalAccessToken(user, name, scopes)
        except OAuthError as refused:
            return response().json(refused.toDict(), refused.status)
        return response().json(result.toDict(), 201)


def _defaultApprovePage(authorization: Any, scopes: list[dict[str, str]], token: str) -> Any:
    items = "".join(f"<li>{html.escape(str(scope['description']))}</li>" for scope in scopes) or "<li>Your basic profile</li>"
    client = html.escape(str(authorization.client.name))
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Authorize {client}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:32rem;margin:4rem auto;padding:0 1rem;color:#222}}
button{{padding:.6rem 1.2rem;border-radius:.4rem;border:1px solid #888;background:#fff;cursor:pointer}}
button.primary{{background:#1d4ed8;color:#fff;border-color:#1d4ed8}}form{{display:inline-block;margin-right:.5rem}}</style></head>
<body><h1>Authorization request</h1><p><strong>{client}</strong> is requesting permission to access your account.</p>
<p>This application will be able to:</p><ul>{items}</ul>
<form method="post" action=""><input type="hidden" name="_token" value="{token}"><button class="primary">Authorize</button></form>
<form method="post" action=""><input type="hidden" name="_token" value="{token}"><input type="hidden" name="_method" value="DELETE"><button>Cancel</button></form>
</body></html>"""
    return response(page)
