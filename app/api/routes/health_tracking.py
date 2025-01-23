from fastapi import APIRouter, HTTPException, Header
from typing import Optional
from datetime import datetime
from pydantic import BaseModel
from firebase_admin import auth, firestore
import logging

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
async def get_impact_analysis(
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
        
        # Analyze impact
        impact_data = {
            'energy_levels': [],
            'moods': [],
            'activity_counts': {}
        }
        
        for action in actions:
            action_data = action.to_dict()
            
            # Track activity counts
            category = action_data.get('category')
            if category:
                impact_data['activity_counts'][category] = impact_data['activity_counts'].get(category, 0) + 1
            
            # Track impact metrics
            impact = action_data.get('impact', {})
            if impact:
                if 'energy_level' in impact:
                    impact_data['energy_levels'].append({
                        'timestamp': action_data.get('timestamp').isoformat(),
                        'level': impact['energy_level'],
                        'activity': f"{category} - {action_data.get('type')}"
                    })
                if 'mood' in impact:
                    impact_data['moods'].append({
                        'timestamp': action_data.get('timestamp').isoformat(),
                        'mood': impact['mood'],
                        'activity': f"{category} - {action_data.get('type')}"
                    })
        
        return {
            "status": "success",
            "impact_data": impact_data
        }
        
    except HTTPException as he:
        raise he
    except Exception as e:
        logger.error(f"Error analyzing impact: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}") 