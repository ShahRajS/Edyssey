import os
import json
import httpx
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

PORT_CLIENT_ID = os.getenv("PORT_CLIENT_ID")
PORT_CLIENT_SECRET = os.getenv("PORT_CLIENT_SECRET")
PORT_API_URL = os.getenv("PORT_API_URL", "https://api.getport.io/v1")

def get_token() -> str:
    payload = {
        "clientId": PORT_CLIENT_ID,
        "clientSecret": PORT_CLIENT_SECRET
    }
    response = httpx.post(f"{PORT_API_URL}/auth/access_token", json=payload)
    response.raise_for_status()
    return response.json()["accessToken"]

def register_blueprint(token: str):
    headers = {"Authorization": f"Bearer {token}"}
    
    # Read blueprint definition
    with open("port_schemas/blueprint_scholarship.json", "r") as f:
        blueprint_data = json.load(f)
        
    identifier = blueprint_data["identifier"]
    
    # Check if blueprint exists
    check_url = f"{PORT_API_URL}/blueprints/{identifier}"
    resp = httpx.get(check_url, headers=headers)
    
    if resp.status_code == 200:
        print(f"Blueprint '{identifier}' already exists. Updating...")
        # Update existing blueprint
        update_resp = httpx.put(check_url, json=blueprint_data, headers=headers)
        update_resp.raise_for_status()
        print(f"Blueprint '{identifier}' updated successfully.")
    elif resp.status_code == 404:
        print(f"Blueprint '{identifier}' does not exist. Creating...")
        # Create new blueprint
        create_resp = httpx.post(f"{PORT_API_URL}/blueprints", json=blueprint_data, headers=headers)
        create_resp.raise_for_status()
        print(f"Blueprint '{identifier}' created successfully.")
    else:
        resp.raise_for_status()

def register_action(token: str):
    headers = {"Authorization": f"Bearer {token}"}
    
    # Read action definition
    with open("port_schemas/action_find_scholarship.json", "r") as f:
        action_data = json.load(f)
        
    action_id = action_data["identifier"]
    
    # Do NOT inject blueprint/blueprintIdentifier at root
    # Check if action exists using the non-deprecated URL
    check_url = f"{PORT_API_URL}/actions/{action_id}"
    resp = httpx.get(check_url, headers=headers)
    
    if resp.status_code == 200:
        print(f"Action '{action_id}' already exists. Updating...")
        update_resp = httpx.put(check_url, json=action_data, headers=headers)
        update_resp.raise_for_status()
        print(f"Action '{action_id}' updated successfully.")
    elif resp.status_code == 404:
        print(f"Action '{action_id}' does not exist. Creating...")
        create_resp = httpx.post(f"{PORT_API_URL}/actions", json=action_data, headers=headers)
        create_resp.raise_for_status()
        print(f"Action '{action_id}' created successfully.")
    else:
        resp.raise_for_status()

def main():
    if not PORT_CLIENT_ID or not PORT_CLIENT_SECRET or "mock" in PORT_CLIENT_ID:
        print("Error: Please set real PORT_CLIENT_ID and PORT_CLIENT_SECRET in .env file.")
        return

    print("Authenticating with Port API...")
    try:
        token = get_token()
        print("Token retrieved successfully.")
        
        print("\n--- Blueprint Registration ---")
        register_blueprint(token)
        
        print("\n--- Action Registration ---")
        register_action(token)
        
        print("\nPort registration completed successfully!")
    except Exception as e:
        print(f"\nError: Failed to register with Port: {e}")
        if hasattr(e, 'response') and e.response is not None:
            print(f"Details: {e.response.text}")

if __name__ == "__main__":
    main()
