from fastapi import APIRouter, HTTPException, Header
from typing import Optional
from datetime import datetime, timedelta
from pydantic import BaseModel
from firebase_admin import auth, firestore
import logging
import pandas as pd
from scipy import stats
import numpy as np
from ..services.gpt_analysis import analyze_health_data

# Initialize logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

router = APIRouter()
db = firestore.client()

class HealthImpact(BaseModel):
    energy_level: str
    mood: str
    pain_level: Optional[str] = None

class HealthAction(BaseModel):
    category: str
    type: str
    timestamp: datetime
    notes: Optional[str] = None
    impact: HealthImpact
    duration: Optional[int] = None
    intensity: Optional[str] = None
    activity_type: Optional[str] = None
    steps: Optional[int] = None
    sleep_hours: Optional[float] = None
    sleep_quality: Optional[str] = None
    quantity: Optional[float] = None
    unit: Optional[str] = None

@router.post("/track-action/{user_id}")
async def track_health_action(
    user_id: str,
    action: HealthAction,
    authorization: str = Header(None)
):
    try:
        # Verify Firebase token
        if not authorization or not authorization.startswith('Bearer '):
            raise HTTPException(status_code=401, detail="Missing or invalid authorization header")
        
        token = authorization.split('Bearer ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                raise HTTPException(status_code=403, detail="Unauthorized access")
        except Exception as e:
            raise HTTPException(status_code=401, detail="Invalid token")

        # Store action in Firestore
        action_data = action.dict()
        action_data['timestamp'] = action.timestamp  # Convert to Firestore timestamp
        
        doc_ref = db.collection('users').document(user_id).collection('health_actions').add(action_data)
        
        return {
            "status": "success",
            "message": "Health action tracked successfully",
            "action_id": doc_ref[1].id
        }
        
    except HTTPException as he:
        raise he
    except Exception as e:
        logger.error(f"Error tracking health action: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")

@router.get("/actions/{user_id}")
async def get_health_actions(
    user_id: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    authorization: str = Header(None)
):
    try:
        # Verify Firebase token
        if not authorization or not authorization.startswith('Bearer '):
            raise HTTPException(status_code=401, detail="Missing or invalid authorization header")
        
        token = authorization.split('Bearer ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                raise HTTPException(status_code=403, detail="Unauthorized access")
        except Exception as e:
            raise HTTPException(status_code=401, detail="Invalid token")

        # Query Firestore
        query = db.collection('users').document(user_id).collection('health_actions')
        
        if start_date:
            start_datetime = datetime.fromisoformat(start_date)
            query = query.where('timestamp', '>=', start_datetime)
        
        if end_date:
            end_datetime = datetime.fromisoformat(end_date)
            query = query.where('timestamp', '<=', end_datetime)
        
        # Execute query
        actions = query.stream()
        
        # Convert to list of dictionaries
        action_list = []
        for action in actions:
            action_data = action.to_dict()
            action_data['id'] = action.id
            # Convert timestamp to ISO format string
            if 'timestamp' in action_data:
                action_data['timestamp'] = action_data['timestamp'].isoformat()
            action_list.append(action_data)
        
        return {
            "status": "success",
            "actions": action_list
        }
        
    except HTTPException as he:
        raise he
    except Exception as e:
        logger.error(f"Error retrieving health actions: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")

@router.get("/impact-analysis/{user_id}")
async def get_impact_analysis(user_id: str, authorization: str = Header(None)):
    """
    Get impact analysis of health actions on lab results using GPT
    """
    try:
        # Verify Firebase token
        token = authorization.split('Bearer ')[1]
        decoded_token = auth.verify_id_token(token)
        
        if decoded_token['uid'] != user_id:
            raise HTTPException(status_code=403, detail="Unauthorized access")
        
        # Get lab results
        lab_results = []
        lab_docs = db.collection('users').document(user_id).collection('labResults').stream()
        for doc in lab_docs:
            lab_data = doc.to_dict()
            if isinstance(lab_data, dict) and 'testResults' in lab_data:
                for test in lab_data['testResults']:
                    if isinstance(test, dict):
                        lab_results.append({
                            'name': str(test.get('name', '')),
                            'value': str(test.get('value', '')),
                            'range': str(test.get('range', '')),
                            'date': str(lab_data.get('uploadDate', ''))
                        })
        
        # Get health actions for the last 90 days
        cutoff_date = datetime.now() - timedelta(days=90)
        action_docs = (
            db.collection('users').document(user_id)
            .collection('health_actions')
            .stream()
        )
        
        # Group actions by type and calculate frequency
        action_counts = {}
        for doc in action_docs:
            try:
                action = doc.to_dict()
                logger.info(f"Raw action data: {action}")  # Log raw action data
                
                if not isinstance(action, dict):
                    continue
                
                # Check for both possible field names
                action_type = str(action.get('actionType', action.get('type', '')))
                if not action_type:
                    logger.warning(f"No action type found in document: {action}")
                    continue
                    
                timestamp = action.get('timestamp')
                
                # Convert Firestore timestamp to datetime if needed
                if hasattr(timestamp, 'timestamp'):
                    timestamp = datetime.fromtimestamp(timestamp.timestamp())
                elif isinstance(timestamp, str):
                    timestamp = datetime.fromisoformat(timestamp)
                
                # Only count actions within the last 90 days
                if timestamp and timestamp >= cutoff_date:
                    if action_type not in action_counts:
                        action_counts[action_type] = 0
                    action_counts[action_type] += 1
            except Exception as e:
                logger.error(f"Error processing action document: {str(e)}")
                continue
        
        logger.info(f"Processed action counts: {action_counts}")  # Log processed counts
        
        # If no health actions found, return appropriate message
        if not action_counts:
            return {
                "message": "No health actions recorded yet. Start tracking your health actions to see their impact on your test results.",
                "status": "no_actions",
                "test_analysis": {},
                "correlations": [],
                "recommendations": [
                    {
                        "category": "Getting Started",
                        "description": "To begin analyzing the impact of your actions on health metrics:",
                        "benefits": "1. Go to the Health Tracking page\n2. Start recording your daily health activities\n3. Return here after a few weeks to see the analysis",
                        "timeline": "Analysis will be available once you have recorded some health actions"
                    }
                ]
            }
        
        # Convert to weekly frequency
        weeks = 90 / 7
        health_actions = [
            {
                'type': action_type,  # Use the action type as is
                'frequency': round(count / weeks, 1)
            }
            for action_type, count in action_counts.items()
        ]
        
        logger.info(f"Formatted health actions: {health_actions}")  # Log formatted actions
        
        if not lab_results:
            return {
                "message": "No lab results found for analysis",
                "status": "no_results",
                "correlations": [],
                "recommendations": []
            }
        
        # Get GPT analysis if we have both lab results and actions
        try:
            analysis = await analyze_health_data(lab_results, health_actions)
            return analysis
        except Exception as e:
            logger.error(f"GPT analysis failed: {str(e)}")
            return {
                "message": "Analysis is currently unavailable. Please try again later.",
                "status": "analysis_error",
                "error": str(e),
                "test_analysis": {},
                "correlations": [],
                "recommendations": []
            }
            
    except Exception as e:
        logger.error(f"Error in impact analysis: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e)) 