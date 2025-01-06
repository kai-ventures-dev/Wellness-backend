import os
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Initialize the ChatGPT model
chat_model = ChatOpenAI(
    model_name="gpt-4",
    temperature=0
)

# Create the standardization prompt template
standardize_template = """You are a medical unit conversion expert. Analyze the vital signs measurements and convert them to standard medical units.

Current vital signs:
{vital_signs}

Please convert to the standard units:
Example:
- Blood Pressure: mmHg
- Heart Rate: bpm

Provide the response in this EXACT format:
STANDARDIZED_VITAL_SIGNS:
[List each vital sign in this format:]
Name | Value | Units

If the units are already standardized, respond with:
MESSAGE:
These vital signs are already in standard medical units. No conversion needed.

Note: Only convert units that have established medical standards. If a measurement uses non-standard units, note that in the response."""

# Create the prompt
standardize_prompt = ChatPromptTemplate.from_template(standardize_template)

# Create the chain
standardize_chain = standardize_prompt | chat_model | StrOutputParser()

def standardize_units(vital_signs: list) -> dict:
    """
    Standardize the units of vital signs measurements
    
    Args:
        vital_signs (list): List of dictionaries containing vital sign measurements
        
    Returns:
        dict: Standardization results with status and either converted values or message
    """
    try:
        # Format vital signs for the prompt
        vital_signs_text = "\n".join([f"{v['name']} | {v['value']} | {v['units']}" for v in vital_signs])
        
        # Get standardization response
        response = standardize_chain.invoke({"vital_signs": vital_signs_text})
        
        # Parse the response
        if "MESSAGE:" in response:
            return {
                "status": "no_change",
                "message": response.split("MESSAGE:")[1].strip()
            }
        
        # Parse standardized vital signs
        standardized_signs = []
        current_section = None
        for line in response.split('\n'):
            line = line.strip()
            if line == "STANDARDIZED_VITAL_SIGNS:":
                current_section = "vital_signs"
                continue
                
            if current_section == "vital_signs" and "|" in line:
                parts = [p.strip() for p in line.split("|")]
                if len(parts) >= 3:
                    standardized_signs.append({
                        "name": parts[0],
                        "value": parts[1],
                        "units": parts[2]
                    })
        
        return {
            "status": "converted",
            "vital_signs": standardized_signs
        }

    except Exception as e:
        return {
            "status": "error",
            "error": str(e)
        }