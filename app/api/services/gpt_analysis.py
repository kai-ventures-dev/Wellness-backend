from typing import Dict, List, Optional
from openai import OpenAI, AsyncOpenAI
from datetime import datetime, timedelta
import os
from pydantic import BaseModel
from dotenv import load_dotenv
import logging

# Initialize logger
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

# Configure OpenAI with error handling
api_key = os.getenv("OPENAI_API_KEY")
if not api_key:
    raise ValueError("OPENAI_API_KEY environment variable is not set")

# Initialize OpenAI client
client = AsyncOpenAI(api_key=api_key)
logger.info("OpenAI client initialized successfully")

class HealthMetricAnalysis(BaseModel):
    test_name: str
    current_value: float
    reference_range: str
    trend: str
    impact_analysis: Dict[str, float]
    recommendations: List[Dict[str, str]]
    expected_timeline: str

async def analyze_health_data(
    lab_results: List[Dict],
    health_actions: List[Dict],
    lookback_days: int = 90
) -> Dict:
    """
    Analyze health data using GPT-4 to provide personalized insights
    """
    try:
        # Debug log the input data
        logger.info(f"Lab Results: {lab_results}")
        logger.info(f"Health Actions: {health_actions}")
        
        # Validate input data
        if not isinstance(lab_results, list) or not isinstance(health_actions, list):
            raise ValueError("Invalid input data format")
            
        # Log input data for debugging
        logger.info(f"Analyzing {len(lab_results)} lab results and {len(health_actions)} health actions")
        
        # Prepare the data for GPT
        prompt = _create_analysis_prompt(lab_results, health_actions, lookback_days)
        
        # Make the API call using the async client
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": """You are a health analytics expert. Analyze the provided health data 
                and provide detailed insights about test results, action impacts, and recommendations. Focus on 
                actionable insights and clear explanations."""},
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=2000
        )
        
        # Get the response content
        response_content = response.choices[0].message.content
        logger.info("Received response from OpenAI")
        
        # Parse and structure the GPT response
        return _parse_gpt_response(response_content)
    except ValueError as ve:
        logger.error(f"Validation error: {str(ve)}")
        raise Exception(f"Invalid data format: {str(ve)}")
    except Exception as e:
        logger.error(f"Error in analyze_health_data: {str(e)}")
        raise Exception(f"GPT analysis failed: {str(e)}")

def _create_analysis_prompt(lab_results: List[Dict], health_actions: List[Dict], lookback_days: int) -> str:
    """
    Create a detailed prompt for GPT analysis
    """
    try:
        # Format lab results
        lab_results_text = "Lab Results:\n"
        for result in lab_results:
            try:
                if not isinstance(result, dict):
                    logger.warning(f"Skipping invalid lab result: {result}")
                    continue
                
                # Get values with safe type conversion and handle special float values
                name = str(result.get('name', 'Unknown Test'))
                
                # Handle value conversion safely
                raw_value = result.get('value', 'No Value')
                try:
                    if isinstance(raw_value, (int, float)):
                        if float('-inf') < float(raw_value) < float('inf'):
                            value = str(raw_value)
                        else:
                            value = 'Value out of range'
                    else:
                        value = str(raw_value)
                except (ValueError, TypeError):
                    value = str(raw_value)
                
                range_val = str(result.get('range', 'No Range'))
                date = str(result.get('date', 'No Date'))
                
                lab_results_text += f"- Test: {name}\n"
                lab_results_text += f"  Value: {value}\n"
                lab_results_text += f"  Reference Range: {range_val}\n"
                lab_results_text += f"  Date: {date}\n\n"
            except Exception as e:
                logger.error(f"Error processing lab result: {str(e)}")
                continue
        
        # Format health actions
        actions_text = "Health Actions (Last 90 days):\n"
        for action in health_actions:
            try:
                if not isinstance(action, dict):
                    logger.warning(f"Skipping invalid health action: {action}")
                    continue
                
                # Get values with safe type conversion
                action_type = str(action.get('type', action.get('actionType', 'Unknown Action')))
                
                # Handle frequency conversion safely
                raw_frequency = action.get('frequency', 0)
                try:
                    if isinstance(raw_frequency, (int, float)):
                        if float('-inf') < float(raw_frequency) < float('inf'):
                            frequency = str(raw_frequency)
                        else:
                            frequency = '0'
                    else:
                        frequency = str(raw_frequency)
                except (ValueError, TypeError):
                    frequency = '0'
                
                duration = str(action.get('duration', 'N/A'))
                
                actions_text += f"- Action: {action_type}\n"
                actions_text += f"  Frequency: {frequency}/week\n"
                actions_text += f"  Duration: {duration}\n\n"
            except Exception as e:
                logger.error(f"Error processing health action: {str(e)}")
                continue
        
        # Debug log the formatted text
        logger.info(f"Formatted lab results text: {lab_results_text}")
        logger.info(f"Formatted actions text: {actions_text}")
        
        json_structure = """
        {
            "test_analysis": {
                "TEST_NAME": {
                    "status": "Current status (High/Low/Normal)",
                    "analysis": "Detailed analysis of the test result and its implications",
                    "recommendations": "Specific recommendations for this test",
                    "metrics": {
                        "value": "current value",
                        "reference_range": "target range",
                        "deviation": "percentage from normal range"
                    }
                }
            },
            "correlations": {
                "ACTION_TYPE": {
                    "frequency": "action frequency",
                    "correlation": "detailed correlation analysis"
                }
            },
            "recommendations": [
                {
                    "category": "recommendation category",
                    "description": "detailed description",
                    "benefits": "expected benefits",
                    "timeline": "expected timeline"
                }
            ],
            "timeline": {
                "milestones": [
                    {
                        "date": "expected date",
                        "description": "milestone description"
                    }
                ]
            }
        }
        """
        
        prompt = f"""
        Please analyze the following health data and provide:
        1. Analysis of each test result, including whether it's in range and trending direction
        2. Correlation between health actions and test results
        3. Personalized recommendations for improvement
        4. Expected timeline for improvements based on current actions
        5. Additional actions that could help improve results
        
        {lab_results_text}
        
        {actions_text}
        
        Please structure your response in JSON format with the following sections:
        {json_structure}
        """
        
        logger.info("Analysis prompt created successfully")
        return prompt
        
    except Exception as e:
        logger.error(f"Error creating analysis prompt: {str(e)}")
        raise Exception(f"Failed to create analysis prompt: {str(e)}")

def _parse_gpt_response(response: str) -> Dict:
    """
    Parse GPT's response into structured data
    """
    try:
        # Extract JSON from response
        import json
        start_idx = response.find("{")
        if start_idx == -1:
            logger.error("No JSON object found in response")
            return {
                "test_analysis": {},
                "correlations": [],
                "recommendations": [],
                "timeline": {}
            }
            
        end_idx = response.rfind("}") + 1
        json_str = response[start_idx:end_idx]
        
        try:
            analysis_data = json.loads(json_str)
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON: {str(e)}")
            return {
                "test_analysis": {},
                "correlations": [],
                "recommendations": [],
                "timeline": {}
            }
        
        # Validate and structure the data with safe access
        result = {
            "test_analysis": {},
            "correlations": [],
            "recommendations": [],
            "timeline": {}
        }
        
        if isinstance(analysis_data, dict):
            # Handle test_analysis with float validation
            test_analysis = analysis_data.get("test_analysis", {})
            if isinstance(test_analysis, dict):
                for test_name, test_data in test_analysis.items():
                    if isinstance(test_data, dict):
                        # Validate numeric values
                        for key, value in test_data.items():
                            if isinstance(value, (int, float)):
                                if not (float('-inf') < float(value) < float('inf')):
                                    test_data[key] = None
            result["test_analysis"] = test_analysis
            
            # Handle other sections
            result["correlations"] = analysis_data.get("correlations", [])
            result["recommendations"] = analysis_data.get("recommendations", [])
            result["timeline"] = analysis_data.get("timeline", {})
        
        return result
        
    except Exception as e:
        logger.error(f"Error parsing GPT response: {str(e)}")
        raise Exception(f"Failed to parse GPT response: {str(e)}") 