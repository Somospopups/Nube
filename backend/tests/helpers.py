def auth(token):
    return {"Authorization": f"Bearer {token}"}


def register(client, email, name, password="password123"):
    return client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "full_name": name},
    )
