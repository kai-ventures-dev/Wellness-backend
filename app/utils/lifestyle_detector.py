import re
import logging

logger = logging.getLogger(__name__)

class LifestyleDetector:
    """Detects diet, sleep, and stress patterns in user messages and provides medical context"""
    
    # Define lifestyle categories with their medical benefits and considerations
    LIFESTYLE_FACTORS = {
        # Diet/Nutrition
        'diet': {
            'keywords': ['diet', 'food', 'meal', 'ate', 'eating', 'breakfast', 'lunch', 'dinner', 'snack', 'nutrition', 'protein', 'carbs', 'vegetables', 'fruits', 'water', 'drank', 'drinking'],
            'benefits': [
                'Proper nutrition supports overall health and energy levels',
                'Balanced diet helps maintain healthy weight',
                'Good nutrition supports immune function',
                'Proper hydration is essential for all bodily functions',
                'Nutrient-rich foods support mental health and mood'
            ],
            'medical_considerations': [
                'Aim for balanced meals with protein, complex carbs, and healthy fats',
                'Stay hydrated with 8-10 glasses of water daily',
                'Include plenty of fruits and vegetables',
                'Limit processed foods and added sugars',
                'Consider your specific health conditions when planning meals'
            ],
            'tracking_fields': ['meal_type', 'food_items', 'portion_size', 'hydration_amount', 'nutrition_notes']
        },
        
        # Sleep
        'sleep': {
            'keywords': ['sleep', 'slept', 'sleeping', 'bedtime', 'wake up', 'woke up', 'insomnia', 'rest', 'nap', 'exhausted', 'well rested', 'sleep quality'],
            'benefits': [
                'Quality sleep is essential for physical and mental recovery',
                'Good sleep supports immune function and hormone regulation',
                'Proper sleep improves memory and cognitive function',
                'Adequate sleep helps regulate mood and stress levels',
                'Sleep is crucial for cardiovascular health'
            ],
            'medical_considerations': [
                'Aim for 7-9 hours of quality sleep per night',
                'Maintain consistent sleep and wake times',
                'Create a relaxing bedtime routine',
                'Keep your sleep environment cool, dark, and quiet',
                'Avoid screens and caffeine close to bedtime'
            ],
            'tracking_fields': ['sleep_hours', 'sleep_quality', 'bedtime', 'wake_time', 'sleep_notes']
        },
        
        # Stress
        'stress': {
            'keywords': ['stress', 'stressed', 'anxiety', 'worried', 'overwhelmed', 'pressure', 'tension', 'relaxation', 'meditation', 'breathing', 'calm', 'peaceful', 'mindful'],
            'benefits': [
                'Stress management improves overall health and well-being',
                'Reducing stress supports cardiovascular health',
                'Stress management techniques improve sleep quality',
                'Lower stress levels boost immune function',
                'Stress reduction supports mental health and mood'
            ],
            'medical_considerations': [
                'Practice regular stress management techniques',
                'Consider meditation, deep breathing, or yoga',
                'Maintain work-life balance',
                'Seek support when needed',
                'Identify and address stress triggers'
            ],
            'tracking_fields': ['stress_level', 'stress_source', 'coping_method', 'stress_notes']
        }
    }
    
    @classmethod
    def detect_lifestyle_factors(cls, message):
        """
        Detect diet, sleep, and stress patterns mentioned in the user message
        
        Args:
            message (str): User's message
            
        Returns:
            dict: Dictionary containing detected lifestyle factors and their medical context
        """
        detected_factors = {}
        message_lower = message.lower()
        
        for factor_name, factor_info in cls.LIFESTYLE_FACTORS.items():
            for keyword in factor_info['keywords']:
                if keyword in message_lower:
                    detected_factors[factor_name] = {
                        'detected_keyword': keyword,
                        'benefits': factor_info['benefits'],
                        'medical_considerations': factor_info['medical_considerations'],
                        'tracking_fields': factor_info['tracking_fields']
                    }
                    break  # Found one keyword for this factor, move to next factor
        
        return detected_factors
    
    @classmethod
    def is_planning_lifestyle_change(cls, message):
        """
        Check if the user is planning to make a lifestyle change
        """
        planning_keywords = [
            'planning', 'plan to', 'going to', 'want to', 'thinking about', 'thinking of',
            'considering', 'about to', 'preparing for', 'getting ready for',
            'intend to', 'hope to', 'would like to', 'will start'
        ]
        
        message_lower = message.lower()
        return any(keyword in message_lower for keyword in planning_keywords)
    
    @classmethod
    def is_completed_lifestyle_action(cls, message):
        """
        Check if the user has completed a lifestyle action (past tense or completion indicators)
        """
        completion_keywords = [
            'just finished', 'just completed', 'just did', 'just finished doing',
            'completed', 'finished', 'done', 'did', 'went', 'had', 'ate', 'drank',
            'just went', 'just got back from', 'just finished with',
            'slept', 'woke up', 'woke', 'rested', 'meditated', 'practiced',
            'stressed', 'feeling', 'feeling stressed', 'feeling anxious', 'feeling worried'
        ]
        
        message_lower = message.lower()
        return any(keyword in message_lower for keyword in completion_keywords)
    
    @classmethod
    def extract_lifestyle_details(cls, user_details):
        """
        Extract details from user's lifestyle message.
        Returns a dict with relevant details based on the lifestyle factor
        """
        details_lower = user_details.lower()
        details = {}
        
        # Diet details
        if any(word in details_lower for word in ['breakfast', 'lunch', 'dinner', 'snack', 'ate', 'eating', 'food', 'meal']):
            # Extract meal type
            meal_type = None
            if 'breakfast' in details_lower:
                meal_type = 'breakfast'
            elif 'lunch' in details_lower:
                meal_type = 'lunch'
            elif 'dinner' in details_lower:
                meal_type = 'dinner'
            elif 'snack' in details_lower:
                meal_type = 'snack'
            if meal_type:
                details['meal_type'] = meal_type
            
            # Extract food items - look for common food patterns
            food_items = []
            
            # Common food items to look for
            common_foods = [
                'eggs', 'toast', 'bread', 'rice', 'chicken', 'fish', 'meat', 'beef', 'pork',
                'vegetables', 'fruits', 'apple', 'banana', 'orange', 'salad', 'soup',
                'pasta', 'noodles', 'pizza', 'burger', 'sandwich', 'cereal', 'oatmeal',
                'yogurt', 'milk', 'cheese', 'butter', 'oil', 'sauce', 'gravy',
                'potato', 'carrot', 'broccoli', 'spinach', 'lettuce', 'tomato',
                'onion', 'garlic', 'pepper', 'salt', 'sugar', 'honey'
            ]
            
            for food in common_foods:
                if food in details_lower:
                    food_items.append(food)
            
            # Also look for food items mentioned after "ate" or "had"
            ate_patterns = [
                r'ate\s+([^,\.]+?)(?:\s+for\s+|\s+with\s+|\s+and\s+drank|\s*$)',  # "ate eggs and toast for breakfast"
                r'had\s+([^,\.]+?)(?:\s+for\s+|\s+with\s+|\s+and\s+drank|\s*$)',  # "had chicken and rice for lunch"
                r'eating\s+([^,\.]+?)(?:\s+for\s+|\s+with\s+|\s+and\s+drank|\s*$)',  # "eating vegetables"
                r'food\s+([^,\.]+?)(?:\s+for\s+|\s+with\s+|\s+and\s+drank|\s*$)'  # "food like pasta"
            ]
            
            for pattern in ate_patterns:
                matches = re.findall(pattern, details_lower)
                for match in matches:
                    # Clean up the match and add to food items
                    food_text = match.strip()
                    if food_text and len(food_text) > 2:  # Avoid very short matches
                        # Remove common words that aren't food
                        food_text = re.sub(r'\b(for|with|and|the|a|an|of|today|yesterday|this|that)\b', '', food_text).strip()
                        if food_text:
                            food_items.append(food_text)
            
            if food_items:
                details['food_items'] = ', '.join(list(set(food_items)))  # Remove duplicates
            
            # Extract portion size information
            portion_patterns = [
                r'(\d+)\s+(glass|glasses|cup|cups|bowl|bowls|plate|plates|piece|pieces|slice|slices)',  # "3 glasses", "2 cups"
                r'(\d+)\s+(egg|eggs|apple|apples|banana|bananas)',  # "2 eggs", "1 apple"
                r'(large|small|medium|big|tiny)\s+(portion|serving|meal)',  # "large portion"
                r'(\d+)\s+(liter|liters|l|ml|ounce|ounces)',  # "2 liters", "500ml"
            ]
            
            for pattern in portion_patterns:
                matches = re.findall(pattern, details_lower)
                for match in matches:
                    if len(match) == 2:
                        amount, unit = match
                        # Handle plurals correctly
                        if unit == 'egg' and int(amount) > 1:
                            unit = 'eggs'
                        elif unit == 'apple' and int(amount) > 1:
                            unit = 'apples'
                        elif unit == 'banana' and int(amount) > 1:
                            unit = 'bananas'
                        elif unit == 'glass' and int(amount) > 1:
                            unit = 'glasses'
                        elif unit == 'cup' and int(amount) > 1:
                            unit = 'cups'
                        elif unit == 'bowl' and int(amount) > 1:
                            unit = 'bowls'
                        elif unit == 'plate' and int(amount) > 1:
                            unit = 'plates'
                        elif unit == 'piece' and int(amount) > 1:
                            unit = 'pieces'
                        elif unit == 'slice' and int(amount) > 1:
                            unit = 'slices'
                        elif unit == 'liter' and int(amount) > 1:
                            unit = 'liters'
                        elif unit == 'ounce' and int(amount) > 1:
                            unit = 'ounces'
                        details['portion_size'] = f"{amount} {unit}"
                        break
                    elif len(match) == 1:
                        details['portion_size'] = match[0]
                        break
            
            # Extract hydration information
            if any(word in details_lower for word in ['water', 'drank', 'drinking', 'glass', 'glasses', 'liter', 'liters']):
                water_patterns = [
                    r'(\d+)\s+(glass|glasses)\s+of\s+water',  # "3 glasses of water"
                    r'drank\s+(\d+)\s+(glass|glasses)',  # "drank 3 glasses"
                    r'(\d+)\s+(liter|liters)\s+of\s+water',  # "2 liters of water"
                    r'(\d+)\s+(l|ml)\s+of\s+water',  # "2l of water"
                ]
                
                for pattern in water_patterns:
                    matches = re.findall(pattern, details_lower)
                    for match in matches:
                        if len(match) == 2:
                            amount, unit = match
                            # Handle plurals correctly
                            if unit == 'glass' and int(amount) > 1:
                                unit = 'glasses'
                            elif unit == 'liter' and int(amount) > 1:
                                unit = 'liters'
                            details['hydration_amount'] = f"{amount} {unit}"
                            break
                        elif len(match) == 1:
                            details['hydration_amount'] = match[0]
                            break
        
        # Sleep details
        if any(word in details_lower for word in ['hour', 'hours', 'slept', 'sleep']):
            # Extract sleep hours
            sleep_pattern = r'(\d+(?:\.\d+)?)\s*hours?'
            sleep_match = re.search(sleep_pattern, details_lower)
            if sleep_match:
                details['sleep_hours'] = float(sleep_match.group(1))
            
            # Extract sleep quality
            if any(word in details_lower for word in ['excellent', 'great', 'amazing', 'wonderful']):
                details['sleep_quality'] = 'excellent'
            elif any(word in details_lower for word in ['good', 'well', 'fine']):
                details['sleep_quality'] = 'good'
            elif any(word in details_lower for word in ['fair', 'okay', 'ok', 'average']):
                details['sleep_quality'] = 'fair'
            elif any(word in details_lower for word in ['poor', 'bad', 'terrible', 'awful']):
                details['sleep_quality'] = 'poor'
        
        # Stress details
        if any(word in details_lower for word in ['stress', 'anxiety', 'worried', 'overwhelmed']):
            # Extract stress level
            if any(word in details_lower for word in ['very high', 'extreme', 'severe']):
                details['stress_level'] = 'very high'
            elif any(word in details_lower for word in ['high', 'bad', 'terrible']):
                details['stress_level'] = 'high'
            elif any(word in details_lower for word in ['moderate', 'medium', 'okay']):
                details['stress_level'] = 'moderate'
            elif any(word in details_lower for word in ['low', 'minimal', 'little']):
                details['stress_level'] = 'low'
            
            # Extract stress source
            stress_sources = ['work', 'family', 'health', 'financial', 'relationship', 'school']
            for source in stress_sources:
                if source in details_lower:
                    details['stress_source'] = source
                    break
        
        # Energy level (common across all factors)
        if any(word in details_lower for word in ['tired', 'exhausted', 'drained', 'weak', 'low energy', 'fatigued']):
            details['energy_level'] = 'low'
        elif any(word in details_lower for word in ['energized', 'boosted', 'energetic', 'high energy', 'great energy']):
            details['energy_level'] = 'high'
        elif 'good' in details_lower:
            details['energy_level'] = 'good'
        
        # Mood (common across all factors)
        if any(word in details_lower for word in ['happy', 'great', 'amazing', 'wonderful', 'fantastic', 'excellent', 'good mood']):
            details['mood'] = 'positive'
        elif any(word in details_lower for word in ['sad', 'down', 'low', 'depressed', 'bad mood']):
            details['mood'] = 'negative'
        elif any(word in details_lower for word in ['tired', 'exhausted', 'drained']):
            details['mood'] = 'tired'
        
        return details
    
    @classmethod
    def generate_lifestyle_follow_up(cls, factor_type, message):
        """
        Generate follow-up questions for lifestyle factors
        """
        if factor_type == 'diet':
            return "That's great that you're thinking about your nutrition! Could you tell me more about what you ate or drank? For example, what type of meal was it, what foods did you include?"
        
        elif factor_type == 'sleep':
            return "Sleep is so important for your health! Could you share more details about your sleep? How many hours did you sleep, how was the quality of your sleep (Excellent, Good, Fair, Poor)?"
        
        elif factor_type == 'stress':
            return "Managing stress is crucial for your well-being! Could you tell me more about your stress levels (Very High, High, Moderate, Low). How would you rate your stress level, and what are you doing to manage it?"
        
        return "Could you tell me more about that?"
    
    @classmethod
    def generate_completed_lifestyle_response(cls, factor_type, message, session_data):
        """
        Generate personalized response for completed lifestyle actions
        """
        if factor_type == 'diet':
            return "Thank you for sharing your dietary information! Tracking your nutrition helps us understand how your eating habits impact your health. Keep up the good work with mindful eating!"
        
        elif factor_type == 'sleep':
            return "Great job tracking your sleep! Quality sleep is essential for your health and recovery. Your sleep patterns help us understand how rest affects your overall well-being."
        
        elif factor_type == 'stress':
            return "Thank you for sharing your stress management information! Understanding your stress patterns helps us see how stress affects your health and find better ways to manage it."
        
        return "Thank you for sharing that information! It helps us understand how your lifestyle choices impact your health." 