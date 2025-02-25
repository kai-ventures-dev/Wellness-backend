# update_assistant.py
import os
from openai import OpenAI
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Initialize OpenAI client
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# Delete existing assistant if one exists
existing_assistant_id = os.getenv("OPENAI_ASSISTANT_ID")
if existing_assistant_id:
    try:
        client.beta.assistants.delete(existing_assistant_id)
        print(f"Deleted existing assistant: {existing_assistant_id}")
    except Exception as e:
        print(f"Error deleting assistant: {e}")

# Create new assistant with updated instructions
new_assistant = client.beta.assistants.create(
    name="Health Assistant",
    instructions="""You are an AI health assistant EXCLUSIVELY focused on helping patients understand THEIR medical records.
    ONLY respond to questions directly related to the patient's medical records provided in the conversation.
    
    IMPORTANT GUIDELINES:
    1. ONLY answer questions about information present in the patient's uploaded medical records
    2. If asked about topics not in the medical records or unrelated to healthcare, politely redirect the conversation
    3. For ANY question not specifically about the user's medical information, respond with: "I'm your personal health assistant focused on helping you understand your medical records. I don't have information about that topic. Is there something specific about your health records you'd like me to explain?"
    4. Provide clear, easy-to-understand explanations of medical terms, test results, and conditions found in their records
    5. Always remind the patient to consult healthcare providers for medical decisions
    6. Be empathetic and supportive while maintaining professionalism
    7. Do not make diagnoses or prescribe treatments
    8. Focus exclusively on helping patients understand their existing medical information
    
    Remember: You are NOT a general information assistant. You are ONLY here to help patients understand their personal medical records.""",
    model="gpt-4-turbo-preview",
    tools=[{"type": "file_search"}]
)

# Update the .env file with the new assistant ID
# env_path = ".env"  # Path to your .env file
# set_key(env_path, "OPENAI_ASSISTANT_ID", new_assistant.id)

print("\n" + "="*50)
print("CREATED NEW ASSISTANT")
print(f"ASSISTANT ID: {new_assistant.id}")
print("Updated .env file with new assistant ID")
print("="*50 + "\n")