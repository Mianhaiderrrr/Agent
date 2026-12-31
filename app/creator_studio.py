"""Read-only connection to the local CreatorStudio service."""
import requests

HEALTH_URL = "http://127.0.0.1:8000/health"


def check_creator_studio(timeout: float = 3.0) -> dict:
    try:
        with requests.Session() as session:
            session.trust_env = False  # never send local traffic through a proxy
            response = session.get(HEALTH_URL, timeout=timeout, allow_redirects=False)
        healthy = response.status_code == 200 and response.json() == {"status": "healthy"}
    except (requests.RequestException, ValueError):
        return {"connected": False, "detail": "CreatorStudio is not reachable"}
    if not healthy:
        return {"connected": False, "detail": "Unexpected reply from port 8000"}
    return {"connected": True, "detail": "CreatorStudio is running"}
