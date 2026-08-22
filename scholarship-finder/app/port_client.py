import os
import logging
import httpx
from opentelemetry import trace
from app.telemetry import get_tracer

logger = logging.getLogger(__name__)

def is_mock_mode() -> bool:
    client_id = os.getenv("PORT_CLIENT_ID", "")
    client_secret = os.getenv("PORT_CLIENT_SECRET", "")
    return (
        not client_id or 
        not client_secret or 
        "mock" in client_id.lower() or 
        "mock" in client_secret.lower()
    )

def get_port_token() -> str:
    """Retrieves an access token from Port API using OAuth credentials."""
    client_id = os.getenv("PORT_CLIENT_ID")
    client_secret = os.getenv("PORT_CLIENT_SECRET")
    api_url = os.getenv("PORT_API_URL", "https://api.getport.io/v1")

    logger.info("Authenticating with Port API...")
    
    payload = {
        "clientId": client_id,
        "clientSecret": client_secret
    }
    
    response = httpx.post(f"{api_url}/auth/access_token", json=payload)
    response.raise_for_status()
    data = response.json()
    return data["accessToken"]

def upsert_scholarship_entity(
    student_name: str,
    scholarship_title: str,
    award_amount: str,
    deadline: str,
    source_url: str,
    extraction_tier: str,
    application_brief: str,
    status: str = "Discovered"
) -> bool:
    """
    Upserts the scholarship match entity to the Port catalog blueprint 'scholarship_match'.
    """
    tracer = get_tracer()
    with tracer.start_as_current_span("port_upsert_entity") as span:
        # Create a unique slug for this match
        student_slug = student_name.lower().replace(" ", "-")
        scholarship_slug = scholarship_title.lower().replace(" ", "-").replace("'", "")
        entity_identifier = f"{student_slug}-{scholarship_slug}"
        
        span.set_attribute("port.entity_identifier", entity_identifier)
        span.set_attribute("port.blueprint", "scholarship_match")
        
        entity_payload = {
            "identifier": entity_identifier,
            "title": scholarship_title,
            "properties": {
                "student_name": student_name,
                "scholarship_title": scholarship_title,
                "award_amount": award_amount,
                "deadline": deadline,
                "source_url": source_url,
                "extraction_tier": extraction_tier,
                "application_brief": application_brief,
                "status": status
            },
            "relations": {}
        }

        logger.info(f"Preparing to upsert entity {entity_identifier} into blueprint 'scholarship_match'")

        if is_mock_mode():
            logger.info("Mock mode active: Simulating Port entity upsert.")
            logger.debug(f"Mock Payload: {entity_payload}")
            span.set_status(trace.StatusCode.OK)
            return True

        try:
            token = get_port_token()
            api_url = os.getenv("PORT_API_URL", "https://api.getport.io/v1")
            
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json"
            }
            
            endpoint = f"{api_url}/blueprints/scholarship_match/entities?upsert=true"
            logger.info(f"Sending POST to Port: {endpoint}")
            
            response = httpx.post(endpoint, json=entity_payload, headers=headers, timeout=10.0)
            
            span.set_attribute("http.status_code", response.status_code)
            
            if response.status_code in [200, 201]:
                logger.info(f"Successfully upserted scholarship match entity: {entity_identifier}")
                span.set_status(trace.StatusCode.OK)
                return True
            else:
                logger.error(f"Failed to upsert entity: HTTP {response.status_code} - {response.text}")
                span.set_status(trace.StatusCode.ERROR, f"HTTP {response.status_code}: {response.text}")
                return False
                
        except Exception as e:
            logger.exception(f"Exception raised during Port entity upsert: {e}")
            span.set_status(trace.StatusCode.ERROR, str(e))
            return False
