from app.main import app


def test_shared_system_and_security_contracts_are_exposed():
    schema = app.openapi()
    assert str(app.url_path_for("readiness")) == "/api/ready"
    assert "/api/health" in schema["paths"]
    assert "/api/version" in schema["paths"]
    assert schema["components"]["securitySchemes"]["HTTPBearer"] == {
        "type": "http",
        "scheme": "bearer",
    }
    assert schema["paths"]["/api/workspaces"]["get"]["security"] == [{"HTTPBearer": []}]


def test_success_responses_have_typed_schemas():
    schema = app.openapi()
    for path, methods in schema["paths"].items():
        for method, operation in methods.items():
            if method.lower() not in {"get", "post", "put", "patch", "delete"}:
                continue
            responses = operation["responses"]
            if "204" in responses:
                continue
            # Single sign-on's start and callback only redirect the browser
            # (303 to the provider, or back to /login with sso_error).
            if set(responses) & {"302", "303", "307"} and not (set(responses) & {"200", "201"}):
                continue
            success = responses.get("200") or responses.get("201")
            assert success is not None, f"{method.upper()} {path} has no success response"
            # The provider's back-channel logout (backend-kit 2.25.0) answers 200 with no
            # body, as OpenID Connect Back-Channel Logout 1.0 says; nothing reads it but
            # the provider.
            if path.endswith("/backchannel-logout") and "content" not in success:
                continue
            content = success["content"]
            # A download describes its bytes under their media types instead.
            response_schema = content.get("application/json", next(iter(content.values())))[
                "schema"
            ]
            assert response_schema, f"{method.upper()} {path} has an empty response schema"
