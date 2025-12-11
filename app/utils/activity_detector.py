import re
import logging

logger = logging.getLogger(__name__)

class ActivityDetector:
    """Detects physical activities in user messages and provides medical context"""
    
    # Define activity categories with their medical benefits and considerations
    ACTIVITIES = {
        # Cardio/Aerobic Activities
        'walking': {
            'keywords': ['walk', 'walked', 'walking', 'stroll', 'strolled', 'steps', 'treadmill walk', 'dog walk', 'nature walk'],
            'benefits': [
                'Improves cardiovascular health and circulation',
                'Strengthens bones and muscles',
                'Helps maintain healthy weight',
                'Reduces risk of chronic diseases like diabetes and heart disease',
                'Boosts mood and mental health'
            ],
            'medical_considerations': [
                'Start with 10-15 minutes and gradually increase duration',
                'Aim for 150 minutes of moderate walking per week',
                'Wear comfortable, supportive shoes',
                'Stay hydrated, especially in hot weather'
            ],
            'frequency_recommendation': '30 minutes daily or 10,000 steps per day'
        },
        
        'running': {
            'keywords': ['run', 'ran', 'running', 'jog', 'jogged', 'jogging', 'sprint', 'sprinted', 'marathon', '5K', '10K'],
            'benefits': [
                'Excellent cardiovascular workout',
                'Strengthens heart and lungs',
                'Burns calories and helps with weight management',
                'Releases endorphins for mood improvement',
                'Builds bone density and muscle strength'
            ],
            'medical_considerations': [
                'Start slowly with walk-run intervals',
                'Get proper running shoes and consider gait analysis',
                'Warm up properly to prevent injuries',
                'Listen to your body and rest when needed',
                'Consult doctor if you have joint problems or heart conditions'
            ],
            'frequency_recommendation': '3-4 times per week with rest days'
        },
        
        'cycling': {
            'keywords': ['bike', 'biked', 'biking', 'cycle', 'cycled', 'cycling', 'spin class', 'stationary bike', 'road bike'],
            'benefits': [
                'Excellent cardiovascular exercise',
                'Strengthens leg muscles and improves joint mobility',
                'Low impact on joints compared to running',
                'Improves balance and coordination',
                'Can be done indoors or outdoors'
            ],
            'medical_considerations': [
                'Adjust bike seat and handlebars for proper fit',
                'Start with shorter rides and gradually increase',
                'Wear helmet for outdoor cycling',
                'Consider indoor cycling for consistent weather conditions'
            ],
            'frequency_recommendation': '3-4 times per week for 30-60 minutes'
        },
        
        'swimming': {
            'keywords': ['swim', 'swam', 'swimming', 'laps', 'pool', 'water workout', 'freestyle', 'backstroke'],
            'benefits': [
                'Full-body workout with low impact on joints',
                'Excellent for cardiovascular health',
                'Improves lung capacity and breathing',
                'Great for rehabilitation and injury recovery',
                'Helps with stress relief and relaxation'
            ],
            'medical_considerations': [
                'Excellent for people with joint problems or arthritis',
                'Start with basic strokes and gradually increase intensity',
                'Consider lessons if you\'re not confident in water',
                'Be aware of pool hygiene and ear protection'
            ],
            'frequency_recommendation': '2-3 times per week for 30-45 minutes'
        },
        
        'dancing': {
            'keywords': ['dance', 'danced', 'dancing', 'zumba', 'salsa', 'ballroom', 'dance class', 'choreography'],
            'benefits': [
                'Improves cardiovascular fitness and endurance',
                'Enhances coordination and balance',
                'Boosts mood and reduces stress',
                'Strengthens muscles and improves flexibility',
                'Great social activity for mental health'
            ],
            'medical_considerations': [
                'Start with beginner classes and gradually progress',
                'Wear appropriate footwear for the dance style',
                'Listen to your body and take breaks when needed',
                'Consider low-impact options if you have joint concerns'
            ],
            'frequency_recommendation': '2-3 times per week for 30-60 minutes'
        },
        
        'hiking': {
            'keywords': ['hike', 'hiked', 'hiking', 'trail', 'mountain', 'nature hike', 'backpacking', 'trekking'],
            'benefits': [
                'Excellent cardiovascular and muscular workout',
                'Improves balance and coordination on uneven terrain',
                'Reduces stress through nature exposure',
                'Strengthens leg muscles and core',
                'Provides vitamin D from sunlight exposure'
            ],
            'medical_considerations': [
                'Start with easy trails and gradually increase difficulty',
                'Wear proper hiking boots and carry adequate water',
                'Check weather conditions and trail difficulty',
                'Consider altitude effects if hiking at elevation'
            ],
            'frequency_recommendation': '1-2 times per week, varying intensity'
        },
        
        'jump_rope': {
            'keywords': ['jump rope', 'skipping', 'skip rope', 'rope jumping', 'cardio rope'],
            'benefits': [
                'Excellent cardiovascular workout',
                'Improves coordination and timing',
                'Strengthens leg muscles and core',
                'Burns calories efficiently',
                'Can be done anywhere with minimal equipment'
            ],
            'medical_considerations': [
                'Start with basic jumps and gradually increase complexity',
                'Use proper form to avoid knee and ankle stress',
                'Wear supportive shoes and exercise on appropriate surface',
                'Begin with short sessions and build endurance'
            ],
            'frequency_recommendation': '3-4 times per week for 10-20 minutes'
        },
        
        'rowing': {
            'keywords': ['row', 'rowed', 'rowing', 'rowing machine', 'crew', 'water rowing', 'ergometer'],
            'benefits': [
                'Full-body workout engaging major muscle groups',
                'Excellent cardiovascular exercise',
                'Low impact on joints',
                'Improves posture and core strength',
                'Great for rehabilitation and injury recovery'
            ],
            'medical_considerations': [
                'Learn proper form to avoid back strain',
                'Start with shorter sessions and gradually increase',
                'Focus on technique before increasing intensity',
                'Consider water rowing for outdoor experience'
            ],
            'frequency_recommendation': '2-3 times per week for 20-30 minutes'
        },
        
        'elliptical': {
            'keywords': ['elliptical', 'elliptical machine', 'cross trainer', 'cardio machine'],
            'benefits': [
                'Low-impact cardiovascular workout',
                'Engages both upper and lower body',
                'Improves cardiovascular fitness',
                'Great for rehabilitation and injury recovery',
                'Can be adjusted for different fitness levels'
            ],
            'medical_considerations': [
                'Excellent for people with joint problems',
                'Start with low resistance and gradually increase',
                'Maintain proper posture throughout workout',
                'Vary resistance and incline for different challenges'
            ],
            'frequency_recommendation': '3-4 times per week for 20-30 minutes'
        },
        
        'stair_climbing': {
            'keywords': ['stairs', 'stair climbing', 'stair stepper', 'step machine', 'climb stairs'],
            'benefits': [
                'Excellent cardiovascular workout',
                'Strengthens leg muscles and glutes',
                'Improves balance and coordination',
                'Burns calories efficiently',
                'Can be done anywhere with stairs'
            ],
            'medical_considerations': [
                'Start with fewer flights and gradually increase',
                'Use handrails for safety if needed',
                'Wear supportive shoes',
                'Consider impact on knees if you have joint issues'
            ],
            'frequency_recommendation': '3-4 times per week for 10-20 minutes'
        },
        
        'basketball': {
            'keywords': ['basketball', 'hoops', 'shooting hoops', 'pickup game', 'court', 'dribbling'],
            'benefits': [
                'Excellent cardiovascular workout',
                'Improves coordination and hand-eye coordination',
                'Builds leg strength and agility',
                'Great social activity and team sport',
                'Improves reflexes and reaction time'
            ],
            'medical_considerations': [
                'Warm up properly to prevent injuries',
                'Wear appropriate basketball shoes',
                'Start with casual play and gradually increase intensity',
                'Be aware of collision risks in competitive play'
            ],
            'frequency_recommendation': '2-3 times per week for 30-60 minutes'
        },
        
        'soccer': {
            'keywords': ['soccer', 'football', 'futsal', 'kick ball', 'soccer practice', 'match'],
            'benefits': [
                'Excellent cardiovascular workout',
                'Improves coordination and foot-eye coordination',
                'Builds leg strength and endurance',
                'Great team sport for social interaction',
                'Improves agility and quick movements'
            ],
            'medical_considerations': [
                'Wear proper soccer cleats and shin guards',
                'Warm up thoroughly to prevent muscle strains',
                'Start with casual play and gradually increase intensity',
                'Be aware of collision and fall risks'
            ],
            'frequency_recommendation': '2-3 times per week for 45-90 minutes'
        },
        
        'tennis': {
            'keywords': ['tennis', 'tennis match', 'tennis practice', 'racquet', 'court', 'serve'],
            'benefits': [
                'Excellent cardiovascular workout',
                'Improves hand-eye coordination',
                'Builds leg strength and agility',
                'Great for social interaction',
                'Improves reflexes and strategic thinking'
            ],
            'medical_considerations': [
                'Learn proper technique to prevent tennis elbow',
                'Wear appropriate tennis shoes',
                'Start with lessons to learn proper form',
                'Warm up properly to prevent injuries'
            ],
            'frequency_recommendation': '2-3 times per week for 45-60 minutes'
        },
        
        'boxing': {
            'keywords': ['box', 'boxed', 'boxing', 'heavy bag', 'punching bag', 'sparring', 'cardio boxing'],
            'benefits': [
                'Excellent cardiovascular workout',
                'Improves coordination and reflexes',
                'Builds upper body strength',
                'Great stress relief and confidence builder',
                'Improves footwork and agility'
            ],
            'medical_considerations': [
                'Start with cardio boxing classes before sparring',
                'Use proper hand wraps and gloves',
                'Learn proper technique to prevent injuries',
                'Consider impact on joints and head'
            ],
            'frequency_recommendation': '2-3 times per week for 30-45 minutes'
        },
        
        'hiit': {
            'keywords': ['HIIT', 'high intensity', 'interval training', 'circuit', 'tabata', 'burst training'],
            'benefits': [
                'Efficient calorie burning in short time',
                'Improves cardiovascular fitness quickly',
                'Boosts metabolism for hours after workout',
                'Can be adapted for any fitness level',
                'Improves both aerobic and anaerobic capacity'
            ],
            'medical_considerations': [
                'Start with longer rest periods and gradually decrease',
                'Listen to your body and don\'t overdo it',
                'Warm up properly before high-intensity intervals',
                'Consult doctor if you have heart conditions'
            ],
            'frequency_recommendation': '2-3 times per week with rest days between'
        },
        
        # Strength Training
        'weightlifting': {
            'keywords': ['weights', 'lifting', 'lifted', 'weightlifting','weight lifting' ,'barbell', 'dumbbells', 'bench press'],
            'benefits': [
                'Builds muscle strength and endurance',
                'Improves bone density and reduces osteoporosis risk',
                'Boosts metabolism and helps with weight management',
                'Enhances functional fitness for daily activities',
                'Improves posture and reduces back pain'
            ],
            'medical_considerations': [
                'Start with proper form and lighter weights',
                'Consider working with a certified trainer initially',
                'Allow adequate rest between muscle groups',
                'Stay hydrated and maintain proper nutrition',
                'Consult doctor if you have heart conditions or injuries'
            ],
            'frequency_recommendation': '2-3 times per week with rest days between sessions'
        },
        
        'bodyweight_exercises': {
            'keywords': ['bodyweight', 'push ups', 'pushups', 'pull ups', 'pullups', 'squats', 'burpees'],
            'benefits': [
                'Builds functional strength without equipment',
                'Improves body awareness and control',
                'Can be done anywhere, anytime',
                'Great for beginners and advanced exercisers',
                'Improves core strength and stability'
            ],
            'medical_considerations': [
                'Start with modified versions and progress gradually',
                'Focus on proper form over quantity',
                'Listen to your body and rest when needed',
                'Can be adapted for different fitness levels'
            ],
            'frequency_recommendation': '3-4 times per week with rest days'
        },
        
        'resistance_band_training': {
            'keywords': ['resistance bands', 'bands', 'elastic bands', 'band workout'],
            'benefits': [
                'Provides variable resistance for strength training',
                'Portable and can be used anywhere',
                'Great for rehabilitation and injury recovery',
                'Improves muscle tone and strength',
                'Low impact and joint-friendly'
            ],
            'medical_considerations': [
                'Start with lighter resistance and gradually increase',
                'Check bands for wear and tear regularly',
                'Use proper form to avoid snapping injuries',
                'Great for people with joint problems'
            ],
            'frequency_recommendation': '2-3 times per week for 20-30 minutes'
        },
        
        'crossfit': {
            'keywords': ['crossfit', 'WOD', 'workout of the day', 'functional fitness', 'box'],
            'benefits': [
                'Improves overall fitness and strength',
                'Builds functional movement patterns',
                'Great community and motivation',
                'Varied workouts prevent boredom',
                'Improves cardiovascular and muscular fitness'
            ],
            'medical_considerations': [
                'Start with beginner classes and proper coaching',
                'Scale workouts to your fitness level',
                'Focus on form over intensity initially',
                'Allow adequate recovery between sessions'
            ],
            'frequency_recommendation': '3-4 times per week with rest days'
        },
        
        'kettlebell_training': {
            'keywords': ['kettlebell', 'kettlebells', 'KB', 'swings', 'kettlebell workout'],
            'benefits': [
                'Improves functional strength and power',
                'Enhances cardiovascular fitness',
                'Builds core strength and stability',
                'Improves balance and coordination',
                'Efficient full-body workouts'
            ],
            'medical_considerations': [
                'Learn proper technique from certified instructor',
                'Start with lighter weights and proper form',
                'Focus on hip hinge movement for swings',
                'Allow adequate rest between sessions'
            ],
            'frequency_recommendation': '2-3 times per week for 20-30 minutes'
        },
        
        'powerlifting': {
            'keywords': ['powerlifting', 'deadlift', 'deadlifted', 'squat', 'bench', 'heavy lifting'],
            'benefits': [
                'Builds maximum strength and power',
                'Improves bone density and muscle mass',
                'Enhances functional strength for daily activities',
                'Builds confidence and mental toughness',
                'Improves overall body composition'
            ],
            'medical_considerations': [
                'Requires proper coaching and technique',
                'Start with lighter weights and perfect form',
                'Allow adequate recovery between sessions',
                'Consult doctor if you have back or joint problems'
            ],
            'frequency_recommendation': '2-3 times per week with adequate rest'
        },
        
        'calisthenics': {
            'keywords': ['calisthenics', 'bodyweight training', 'street workout', 'bar work'],
            'benefits': [
                'Builds functional strength and control',
                'Improves body awareness and coordination',
                'Can be done with minimal equipment',
                'Great for building relative strength',
                'Improves flexibility and mobility'
            ],
            'medical_considerations': [
                'Start with basic movements and progress gradually',
                'Focus on proper form and control',
                'Build strength before attempting advanced moves',
                'Great for people who prefer bodyweight exercises'
            ],
            'frequency_recommendation': '3-4 times per week with rest days'
        },
        
        'machine_weights': {
            'keywords': ['gym machines', 'weight machines', 'cable machine', 'leg press'],
            'benefits': [
                'Provides guided movement patterns',
                'Good for beginners learning proper form',
                'Can isolate specific muscle groups',
                'Safer than free weights for some exercises',
                'Easy to adjust resistance levels'
            ],
            'medical_considerations': [
                'Adjust machines to your body size and proportions',
                'Start with lighter weights and proper form',
                'Don\'t rely solely on machines - include free weights',
                'Great for rehabilitation and injury recovery'
            ],
            'frequency_recommendation': '2-3 times per week for 30-45 minutes'
        },
        
        'functional_training': {
            'keywords': ['functional training', 'movement training', 'functional fitness'],
            'benefits': [
                'Improves movement patterns for daily activities',
                'Enhances balance and coordination',
                'Builds strength that transfers to real life',
                'Reduces risk of injury in daily activities',
                'Improves overall quality of movement'
            ],
            'medical_considerations': [
                'Focus on proper movement patterns',
                'Start with basic movements and progress gradually',
                'Consider your daily activities and goals',
                'Great for people of all ages and fitness levels'
            ],
            'frequency_recommendation': '2-3 times per week for 30-45 minutes'
        },
        
        'circuit_training': {
            'keywords': ['circuit', 'circuit training', 'station workout', 'rounds'],
            'benefits': [
                'Efficient full-body workout in short time',
                'Improves cardiovascular and muscular fitness',
                'Prevents boredom with varied exercises',
                'Can be adapted for any fitness level',
                'Great for time-efficient workouts'
            ],
            'medical_considerations': [
                'Start with longer rest periods between stations',
                'Focus on form over speed initially',
                'Listen to your body and rest when needed',
                'Can be done with minimal equipment'
            ],
            'frequency_recommendation': '2-3 times per week for 20-30 minutes'
        },
        
        'olympic_lifting': {
            'keywords': ['olympic lifting', 'clean and jerk', 'snatch', 'oly lifting'],
            'benefits': [
                'Builds explosive power and strength',
                'Improves coordination and timing',
                'Enhances athletic performance',
                'Builds full-body strength and power',
                'Improves mobility and flexibility'
            ],
            'medical_considerations': [
                'Requires proper coaching and technique',
                'Start with lighter weights and perfect form',
                'Focus on mobility and flexibility first',
                'Not recommended for beginners without coaching'
            ],
            'frequency_recommendation': '2-3 times per week with adequate rest'
        },
        
        'isometric_exercises': {
            'keywords': ['isometric', 'plank', 'planked', 'planking', 'wall sit', 'hold'],
            'benefits': [
                'Builds static strength and stability',
                'Improves core strength and posture',
                'Can be done anywhere with no equipment',
                'Great for rehabilitation and injury recovery',
                'Improves muscle endurance'
            ],
            'medical_considerations': [
                'Start with shorter holds and gradually increase',
                'Focus on proper form and breathing',
                'Don\'t hold breath during exercises',
                'Great for people with joint problems'
            ],
            'frequency_recommendation': '3-4 times per week for 10-15 minutes'
        },
        
        # Flexibility & Recovery
        'yoga': {
            'keywords': ['yoga', 'yoga class', 'vinyasa', 'hatha', 'hot yoga', 'yin yoga', 'asana', 'namaste'],
            'benefits': [
                'Improves flexibility and joint mobility',
                'Reduces stress and anxiety through mindful breathing',
                'Enhances balance and core strength',
                'May help lower blood pressure and heart rate',
                'Supports mental health and emotional well-being'
            ],
            'medical_considerations': [
                'Consult your doctor if you have certain medical conditions like glaucoma, sciatica, or pregnancy',
                'Start with beginner poses and gradually progress',
                'Listen to your body and avoid overstretching',
                'Some poses may need modification for specific health conditions'
            ],
            'frequency_recommendation': '2-3 times per week for general health benefits'
        },
        
        'stretching': {
            'keywords': ['stretch', 'stretched', 'stretching', 'flexibility', 'warm up', 'cool down'],
            'benefits': [
                'Improves flexibility and range of motion',
                'Reduces muscle tension and soreness',
                'Improves posture and alignment',
                'Enhances athletic performance',
                'Reduces risk of injury'
            ],
            'medical_considerations': [
                'Warm up before stretching',
                'Hold stretches for 15-30 seconds',
                'Don\'t bounce or force stretches',
                'Breathe normally during stretches'
            ],
            'frequency_recommendation': 'Daily for 10-15 minutes'
        },
        
        'pilates': {
            'keywords': ['pilates', 'pilates class', 'reformer', 'mat pilates', 'core work'],
            'benefits': [
                'Improves core strength and stability',
                'Enhances posture and alignment',
                'Increases flexibility and mobility',
                'Improves body awareness and control',
                'Great for rehabilitation and injury recovery'
            ],
            'medical_considerations': [
                'Start with beginner classes and proper instruction',
                'Focus on proper form and breathing',
                'Great for people with back problems',
                'Can be adapted for different fitness levels'
            ],
            'frequency_recommendation': '2-3 times per week for 45-60 minutes'
        },
        
        'foam_rolling': {
            'keywords': ['foam roll', 'foam rolling', 'rolling', 'myofascial release', 'recovery'],
            'benefits': [
                'Reduces muscle tension and soreness',
                'Improves flexibility and range of motion',
                'Enhances blood flow and recovery',
                'Helps break up muscle adhesions',
                'Can be done as part of warm-up or cool-down'
            ],
            'medical_considerations': [
                'Start with gentle pressure and gradually increase',
                'Avoid rolling over bones or joints',
                'Don\'t roll over areas of acute pain',
                'Great for post-workout recovery'
            ],
            'frequency_recommendation': 'Daily for 10-15 minutes'
        },
        
        'meditation': {
            'keywords': ['meditate', 'meditated', 'meditation', 'mindfulness', 'breathing', 'zen'],
            'benefits': [
                'Reduces stress and anxiety',
                'Improves focus and concentration',
                'Enhances emotional well-being',
                'May help lower blood pressure',
                'Improves sleep quality'
            ],
            'medical_considerations': [
                'Start with short sessions and gradually increase',
                'Find a quiet, comfortable space',
                'Focus on breathing and let thoughts pass',
                'Can be done anywhere, anytime'
            ],
            'frequency_recommendation': 'Daily for 10-20 minutes'
        },
        
        'massage': {
            'keywords': ['massage', 'massage therapy', 'deep tissue', 'sports massage', 'bodywork'],
            'benefits': [
                'Reduces muscle tension and soreness',
                'Improves blood flow and circulation',
                'Enhances relaxation and stress relief',
                'Aids in recovery from exercise',
                'Improves flexibility and range of motion'
            ],
            'medical_considerations': [
                'Consult with licensed massage therapist',
                'Communicate your needs and any health conditions',
                'Drink plenty of water after massage',
                'Great for recovery and relaxation'
            ],
            'frequency_recommendation': '1-2 times per month for maintenance'
        },
        
        'sauna': {
            'keywords': ['sauna', 'steam room', 'heat therapy', 'sweat session', 'infrared sauna'],
            'benefits': [
                'Promotes relaxation and stress relief',
                'Improves circulation and blood flow',
                'May help with muscle recovery',
                'Enhances detoxification through sweating',
                'Improves skin health'
            ],
            'medical_considerations': [
                'Stay hydrated before, during, and after',
                'Limit sessions to 15-20 minutes',
                'Consult doctor if you have heart conditions',
                'Don\'t use if pregnant or have certain medical conditions'
            ],
            'frequency_recommendation': '2-3 times per week for 15-20 minutes'
        },
        
        'tai_chi': {
            'keywords': ['tai chi', 'taichi', 'moving meditation', 'qigong', 'chi kung'],
            'benefits': [
                'Improves balance and coordination',
                'Reduces stress and anxiety',
                'Enhances flexibility and mobility',
                'Improves posture and body awareness',
                'Great for people of all ages'
            ],
            'medical_considerations': [
                'Start with beginner classes and proper instruction',
                'Focus on slow, controlled movements',
                'Great for people with balance issues',
                'Can be adapted for different fitness levels'
            ],
            'frequency_recommendation': '3-4 times per week for 20-30 minutes'
        },
        
        # Sports & Recreation
        'golf': {
            'keywords': ['golf', 'golfed', 'golfing', 'driving range', '18 holes', 'putting', 'tee time'],
            'benefits': [
                'Provides moderate cardiovascular exercise',
                'Improves coordination and focus',
                'Great for social interaction',
                'Enhances mental concentration',
                'Can be enjoyed at any age'
            ],
            'medical_considerations': [
                'Warm up properly before playing',
                'Use proper technique to avoid back strain',
                'Stay hydrated during play',
                'Consider using a cart if walking is difficult'
            ],
            'frequency_recommendation': '1-2 times per week for 2-4 hours'
        },
        
        'volleyball': {
            'keywords': ['volleyball', 'beach volleyball', 'spike', 'serve', 'court', 'net'],
            'benefits': [
                'Improves cardiovascular fitness',
                'Enhances coordination and reflexes',
                'Builds leg strength and jumping ability',
                'Great team sport for social interaction',
                'Improves hand-eye coordination'
            ],
            'medical_considerations': [
                'Warm up properly to prevent injuries',
                'Use proper technique for jumping and landing',
                'Be aware of collision risks',
                'Great for improving vertical jump'
            ],
            'frequency_recommendation': '1-2 times per week for 60-90 minutes'
        },
        
        'baseball_softball': {
            'keywords': ['baseball', 'softball', 'batting practice', 'catch', 'diamond', 'innings'],
            'benefits': [
                'Improves hand-eye coordination',
                'Builds arm strength and throwing ability',
                'Enhances strategic thinking',
                'Great team sport for social interaction',
                'Provides moderate cardiovascular exercise'
            ],
            'medical_considerations': [
                'Warm up properly before playing',
                'Use proper throwing technique to avoid arm injuries',
                'Stay hydrated during games',
                'Great for people of all ages'
            ],
            'frequency_recommendation': '1-2 times per week for 2-3 hours'
        },
        
        'rock_climbing': {
            'keywords': ['climbing', 'rock climbing', 'bouldering', 'indoor climbing', 'gym climbing'],
            'benefits': [
                'Builds upper body and core strength',
                'Improves problem-solving skills',
                'Enhances flexibility and mobility',
                'Great for mental focus and concentration',
                'Provides full-body workout'
            ],
            'medical_considerations': [
                'Start with indoor climbing and proper instruction',
                'Use proper safety equipment and techniques',
                'Build strength gradually to avoid injuries',
                'Great for building grip strength'
            ],
            'frequency_recommendation': '2-3 times per week for 60-90 minutes'
        },
        
        'martial_arts': {
            'keywords': ['martial arts', 'karate', 'judo', 'taekwondo', 'MMA', 'dojo', 'sparring'],
            'benefits': [
                'Improves self-defense skills',
                'Enhances discipline and focus',
                'Builds strength and flexibility',
                'Great for stress relief and confidence',
                'Improves coordination and reflexes'
            ],
            'medical_considerations': [
                'Start with beginner classes and proper instruction',
                'Use appropriate protective equipment',
                'Focus on technique before intensity',
                'Great for building confidence and discipline'
            ],
            'frequency_recommendation': '2-3 times per week for 60-90 minutes'
        },
        
        'badminton': {
            'keywords': ['badminton', 'shuttlecock', 'racquet sport', 'birdie', 'court'],
            'benefits': [
                'Improves cardiovascular fitness',
                'Enhances hand-eye coordination',
                'Builds leg strength and agility',
                'Great for social interaction',
                'Improves reflexes and quick movements'
            ],
            'medical_considerations': [
                'Warm up properly before playing',
                'Use proper technique to avoid wrist injuries',
                'Stay hydrated during play',
                'Great for improving agility'
            ],
            'frequency_recommendation': '1-2 times per week for 60-90 minutes'
        },
        
        'table_tennis': {
            'keywords': ['ping pong', 'table tennis', 'paddle', 'tournament', 'rally'],
            'benefits': [
                'Improves hand-eye coordination',
                'Enhances reflexes and reaction time',
                'Provides moderate cardiovascular exercise',
                'Great for social interaction',
                'Can be played at any age'
            ],
            'medical_considerations': [
                'Use proper technique to avoid wrist strain',
                'Stay hydrated during play',
                'Great for improving reflexes',
                'Can be played indoors year-round'
            ],
            'frequency_recommendation': '2-3 times per week for 30-60 minutes'
        },
        
        'racquetball_squash': {
            'keywords': ['racquetball', 'squash', 'court sport', 'racquet', 'wall ball'],
            'benefits': [
                'Excellent cardiovascular workout',
                'Improves coordination and reflexes',
                'Builds leg strength and agility',
                'Great for stress relief',
                'Improves strategic thinking'
            ],
            'medical_considerations': [
                'Warm up properly to prevent injuries',
                'Use proper eye protection',
                'Stay hydrated during play',
                'Great for improving cardiovascular fitness'
            ],
            'frequency_recommendation': '2-3 times per week for 45-60 minutes'
        },
        
        # Low-Impact & Therapeutic
        'water_walking': {
            'keywords': ['water walking', 'aqua fitness', 'pool walking', 'water aerobics', 'hydro'],
            'benefits': [
                'Low-impact exercise for joint health',
                'Provides resistance for strength building',
                'Great for rehabilitation and injury recovery',
                'Improves cardiovascular fitness',
                'Reduces stress on joints'
            ],
            'medical_considerations': [
                'Excellent for people with joint problems',
                'Start with shallow water and gradually progress',
                'Stay hydrated even in water',
                'Great for rehabilitation programs'
            ],
            'frequency_recommendation': '2-3 times per week for 30-45 minutes'
        },
        
        'chair_exercises': {
            'keywords': ['chair exercises', 'seated workout', 'senior fitness', 'accessibility'],
            'benefits': [
                'Improves strength and mobility',
                'Great for people with limited mobility',
                'Can be done anywhere with a chair',
                'Improves balance and coordination',
                'Enhances independence and quality of life'
            ],
            'medical_considerations': [
                'Use stable, non-rolling chair',
                'Start with simple movements and progress gradually',
                'Great for people with balance issues',
                'Can be adapted for different fitness levels'
            ],
            'frequency_recommendation': 'Daily for 15-20 minutes'
        },
        
        'physical_therapy': {
            'keywords': ['physical therapy', 'PT', 'rehab', 'rehabilitation', 'therapy exercises'],
            'benefits': [
                'Improves mobility and function',
                'Reduces pain and inflammation',
                'Enhances recovery from injury or surgery',
                'Improves strength and flexibility',
                'Prevents future injuries'
            ],
            'medical_considerations': [
                'Work with licensed physical therapist',
                'Follow prescribed exercise program',
                'Communicate any pain or concerns',
                'Great for injury recovery and prevention'
            ],
            'frequency_recommendation': 'As prescribed by healthcare provider'
        },
        
        'balance_training': {
            'keywords': ['balance', 'balance training', 'stability', 'wobble board', 'balance pad'],
            'benefits': [
                'Improves balance and stability',
                'Reduces risk of falls',
                'Enhances coordination and proprioception',
                'Improves core strength',
                'Great for people of all ages'
            ],
            'medical_considerations': [
                'Start with simple exercises and progress gradually',
                'Use support if needed for safety',
                'Great for fall prevention',
                'Can be done anywhere with minimal equipment'
            ],
            'frequency_recommendation': 'Daily for 10-15 minutes'
        },
        
        'breathing_exercises': {
            'keywords': ['breathing', 'breath work', 'pranayama', 'deep breathing', 'respiratory'],
            'benefits': [
                'Reduces stress and anxiety',
                'Improves lung capacity and function',
                'Enhances relaxation and focus',
                'May help lower blood pressure',
                'Improves sleep quality'
            ],
            'medical_considerations': [
                'Start with simple breathing exercises',
                'Focus on slow, deep breaths',
                'Can be done anywhere, anytime',
                'Great for stress management'
            ],
            'frequency_recommendation': 'Daily for 5-10 minutes'
        },
        
        'gentle_movement': {
            'keywords': ['gentle movement', 'light activity', 'easy workout', 'mobility'],
            'benefits': [
                'Improves mobility and flexibility',
                'Reduces stiffness and joint pain',
                'Enhances circulation and blood flow',
                'Great for people with limited mobility',
                'Improves overall well-being'
            ],
            'medical_considerations': [
                'Start with simple movements and progress gradually',
                'Listen to your body and don\'t overdo it',
                'Great for people recovering from illness or injury',
                'Can be adapted for any fitness level'
            ],
            'frequency_recommendation': 'Daily for 10-20 minutes'
        },
        
        'outdoor_activities': {
            'keywords': ['gardening', 'yard work', 'outdoor chores', 'lawn work', 'landscaping'],
            'benefits': [
                'Provides moderate physical activity',
                'Improves mood through nature exposure',
                'Enhances flexibility and strength',
                'Great for stress relief',
                'Provides vitamin D from sunlight'
            ],
            'medical_considerations': [
                'Use proper body mechanics to avoid back strain',
                'Stay hydrated and take breaks as needed',
                'Wear appropriate protective gear',
                'Great for people who enjoy being outdoors'
            ],
            'frequency_recommendation': '2-3 times per week for 30-60 minutes'
        }
    }
    
    @classmethod
    def detect_activities(cls, message):
        """
        Detect physical activities mentioned in the user message
        
        Args:
            message (str): User's message
            
        Returns:
            dict: Dictionary containing detected activities and their medical context
        """
        detected_activities = {}
        message_lower = message.lower()
        
        for activity_name, activity_info in cls.ACTIVITIES.items():
            for keyword in activity_info['keywords']:
                if keyword in message_lower:
                    detected_activities[activity_name] = {
                        'detected_keyword': keyword,
                        'benefits': activity_info['benefits'],
                        'medical_considerations': activity_info['medical_considerations'],
                        'frequency_recommendation': activity_info['frequency_recommendation']
                    }
                    break  # Found one keyword for this activity, move to next activity
        
        return detected_activities
    
    @classmethod
    def generate_activity_response(cls, detected_activities, user_message):
        """
        Generate a natural, conversational medical response for detected activities.
        """
        if not detected_activities:
            return None

        # Extract activity details
        details = cls.extract_completed_activity_details(user_message)
        details_lower = user_message.lower()

        response_parts = []
        for activity_name, activity_data in detected_activities.items():
            activity_title = activity_name.replace('_', ' ').title()
            
            # Check if we have meaningful extracted details to use personalized response
            has_meaningful_details = (
                details.get('duration') or 
                details.get('intensity') or 
                details.get('energy_level') or 
                details.get('mood') or 
                details.get('pain_level') != 'none'
            )
            
            # Build a more personalized response based on the user's details
            if has_meaningful_details:
                duration_str = details.get('duration', 'session')
                intensity = details.get('intensity', '')
                energy = details.get('energy_level', '')
                mood = details.get('mood', '')
                pain = details.get('pain_level', '')
                
                response = f"It sounds like you had a productive {duration_str} of {activity_title.lower()}"
                
                # Add mood/energy feedback
                if mood == 'positive' or energy == 'high':
                    response += ", and it's wonderful to hear that you're feeling happy afterward!"
                elif mood == 'tired' or energy == 'low':
                    response += ", and it's quite normal to feel a bit tired, especially after a longer session."
                else:
                    response += "!"
                
                # Add intensity and pain feedback
                if intensity == 'light':
                    response += " Starting with light intensity is a great way to build consistency."
                elif intensity == 'moderate':
                    response += " Moderate intensity is perfect for building endurance and health benefits."
                elif intensity == 'vigorous':
                    response += " You're really challenging yourself with vigorous intensity - great work!"
                
                if pain == 'mild':
                    response += " Some mild discomfort can happen as your body adjusts to the activity."
                elif pain == 'moderate' or pain == 'severe':
                    response += " If the pain persists or worsens, consider consulting a healthcare provider."
                
                # Add benefits and encouragement
                benefits = activity_data['benefits'][:2]
                response += f" {activity_title} is a fantastic way to {benefits[0].lower()}"
                if len(benefits) > 1:
                    response += f" and {benefits[1].lower()}"
                response += ", so you're doing something great for your body. "
                
                # Add final guidance
                response += "Just remember to listen to your body and take it easy if you need to. "
                if pain in ['moderate', 'severe']:
                    response += "If the pain persists or worsens, consider consulting a healthcare provider. "
                response += "Keep up the excellent work!"
                
            else:
                # Use the standard response for general activity mentions
                benefits = ', '.join(activity_data['benefits'][:3])
                considerations = ', '.join(activity_data['medical_considerations'][:2])
                freq = activity_data['frequency_recommendation']

                response = (
                    f"It's wonderful that you're interested in {activity_title.lower()}! "
                    f"{activity_title} offers many health benefits, such as {benefits}. "
                    f"Just remember: {considerations}. "
                    f"For most people, a good goal is {freq}. "
                    "As always, listen to your body and consult your healthcare provider if you have any concerns. "
                    "Keep up the great work—consistency is key to long-term health!"
                )
            
            response_parts.append(response)

        return '\n\n'.join(response_parts)
    
    @classmethod
    def is_activity_related_message(cls, message):
        """
        Check if the message is related to physical activities
        
        Args:
            message (str): User's message
            
        Returns:
            bool: True if activity-related, False otherwise
        """
        detected = cls.detect_activities(message)
        return len(detected) > 0 

    @classmethod
    def is_planning_activity(cls, message):
        """
        Check if the user is planning to do an activity (not just mentioning it)
        """
        planning_keywords = [
            'planning', 'plan to', 'going to','going for', 'want to', 'thinking about', 'thinking of',
            'considering', 'about to', 'preparing for', 'getting ready for',
            'intend to', 'aim to', 'hope to', 'would like to'
        ]
        
        message_lower = message.lower()
        return any(keyword in message_lower for keyword in planning_keywords)
    
    @classmethod
    def is_completed_activity(cls, message):
        """
        Check if the user has completed an activity (past tense or completion indicators)
        """
        completion_keywords = [
            'just finished', 'just completed', 'just did', 'just finished doing',
            'completed', 'finished', 'done', 'did', 'went', 'went for','I did',
            'just went', 'just got back from', 'just finished with',
            'had a', 'had an','have','have done', 'went for a', 'went for an',
            'spent time', 'spent some time', 'took time', 'took some time'
        ]
        
        message_lower = message.lower()
        return any(keyword in message_lower for keyword in completion_keywords)
    
    @classmethod
    def generate_planning_follow_up(cls, activity_name, user_message):
        """
        Generate follow-up questions when user is planning an activity
        """
        activity_title = activity_name.replace('_', ' ').title()
        
        # Activity-specific follow-up questions
        follow_up_questions = {
            'walking': [
                "How long are you planning to walk?",
                "Where are you thinking of walking - around your neighborhood, a park, or somewhere else?",
                "What time of day works best for you?"
            ],
            'running': [
                "How far or how long are you planning to run?",
                "Are you thinking of running outdoors or on a treadmill?",
                "What's your current fitness level with running?"
            ],
            'cycling': [
                "How long are you planning to cycle?",
                "Are you thinking of indoor cycling or outdoor riding?",
                "Do you have access to a bike or will you need to get one?"
            ],
            'swimming': [
                "How long are you planning to swim?",
                "Do you have access to a pool nearby?",
                "What's your comfort level in the water?"
            ],
            'yoga': [
                "How long are you planning for each session?",
                "Are you thinking of joining a class or practicing at home?",
                "Do you have any experience with yoga?"
            ],
            'gym': [
                "How long are you planning to spend at the gym?",
                "What types of exercises are you most interested in?",
                "Do you have access to a gym or are you thinking of joining one?"
            ],
            'dancing': [
                "How long are you planning for each session?",
                "Are you thinking of joining a class or dancing at home?",
                "What style of dance interests you most?"
            ],
            'hiking': [
                "How long are you planning to hike?",
                "What type of terrain are you thinking of - easy trails or more challenging ones?",
                "Do you have hiking gear or will you need to get some?"
            ]
        }
        
        # Get activity-specific questions or use general ones
        questions = follow_up_questions.get(activity_name, [
            "How long are you planning for each session?",
            "Where are you thinking of doing this activity?",
            "What's your current experience level with this activity?"
        ])
        
        # Build natural follow-up response
        response = (
            f"That's great that you're planning to {activity_title.lower()}! "
            f"I'd love to help you make the most of your {activity_title.lower()} experience. "
            f"To give you the best personalized advice, could you tell me: "
        )
        
        # Add questions naturally
        for i, question in enumerate(questions):
            if i == 0:
                response += f"{question} "
            elif i == len(questions) - 1:
                response += f"Also, {question.lower()} "
            else:
                response += f"And {question.lower()} "
        
        response += "Once I know these details, I can provide you with specific recommendations and benefits tailored to your plan!"
        
        return response
    
    @classmethod
    def generate_completed_activity_follow_up(cls, activity_name, user_message):
        """
        Generate follow-up questions when user has completed an activity
        """
        activity_title = activity_name.replace('_', ' ').title()
        
        # Build natural follow-up response with friendly questions
        response = (
            f"Great job on completing your {activity_title.lower()}! That's fantastic! "
            f"I'd love to hear more about your experience to help track your progress and provide personalized insights. "
            f"Could you tell me:\n\n"
            f"• How long did you spend on this {activity_title.lower()} session?\n"
            f"• What was the intensity level like - was it light, moderate, or vigorous?\n"
            f"• How are you feeling energy-wise right now?\n"
            f"• What's your mood like after the activity?\n"
            f"• Are you experiencing any pain or discomfort?\n\n"
            f"These details will help me give you better recommendations and track how different activities affect you!"
        )
        
        return response
    
    @classmethod
    def generate_personalized_activity_response(cls, activity_name, user_details, session_data):
        """
        Generate personalized response based on user's activity details
        """
        activity_title = activity_name.replace('_', ' ').title()
        activity_info = cls.ACTIVITIES.get(activity_name, {})
        
        # Extract key information from user's response
        details_lower = user_details.lower()
        
        # Determine duration
        duration = "your planned session"
        if any(word in details_lower for word in ['30 minutes', 'half hour', '30 min']):
            duration = "30 minutes"
        elif any(word in details_lower for word in ['1 hour', '60 minutes', 'hour']):
            duration = "1 hour"
        elif any(word in details_lower for word in ['45 minutes', '45 min']):
            duration = "45 minutes"
        elif any(word in details_lower for word in ['20 minutes', '20 min']):
            duration = "20 minutes"
        elif any(word in details_lower for word in ['15 minutes', '15 min']):
            duration = "15 minutes"
        
        # Determine location/type
        location_type = "your chosen location"
        if any(word in details_lower for word in ['home', 'house', 'indoors', 'inside']):
            location_type = "at home"
        elif any(word in details_lower for word in ['gym', 'fitness center', 'club']):
            location_type = "at the gym"
        elif any(word in details_lower for word in ['park', 'outdoors', 'outside', 'trail']):
            location_type = "outdoors"
        elif any(word in details_lower for word in ['pool', 'swimming pool']):
            location_type = "at the pool"
        
        # Determine experience level
        experience = "beginner"
        if any(word in details_lower for word in ['experienced', 'advanced', 'been doing', 'practice']):
            experience = "experienced"
        elif any(word in details_lower for word in ['intermediate', 'some experience', 'done before']):
            experience = "intermediate"
        
        # Build personalized response
        benefits = ', '.join(activity_info.get('benefits', [])[:3])
        considerations = ', '.join(activity_info.get('medical_considerations', [])[:2])
        freq = activity_info.get('frequency_recommendation', 'regular sessions')
        
        response = (
            f"Perfect! Based on your plan to {activity_title.lower()} for {duration} {location_type}, "
            f"here's what you can expect:\n\n"
            f"{duration} {activity_title.lower()} session will provide excellent health benefits, "
            f"including {benefits}. Since you're planning to do this {location_type}, "
            f"remember to {considerations}. "
            f"For someone at your level, {freq} would be ideal to build consistency.\n\n"
            f"Given your {experience} level, I'd recommend starting at a comfortable pace and "
            f"gradually increasing intensity. Listen to your body and don't hesitate to "
            f"adjust your plan based on how you feel.\n\n"
            f"do you have any questions about getting started with your {activity_title.lower()} plan?"
           
        )
        
        return response
    
    @classmethod
    def generate_completed_activity_personalized_response(cls, activity_name, user_details, session_data):
        """
        Generate personalized response based on completed activity details
        """
        activity_title = activity_name.replace('_', ' ').title()
        activity_info = cls.ACTIVITIES.get(activity_name, {})
        
        # Get details either from the message or from session_data
        if isinstance(session_data.get('details'), dict):
            details = session_data['details']
        else:
            details = cls.extract_completed_activity_details(user_details)
        
        # Build personalized response based on the details
        benefits = ', '.join(activity_info.get('benefits', [])[:2])
        
        response = f"Thank you for sharing those details about your {activity_title.lower()} session! "
        
        # Duration feedback
        duration = details.get('duration')
        if duration:
            response += f"Your {duration} session is a great duration for {activity_title.lower()}. "
        
        # Intensity feedback
        intensity = details.get('intensity')
        if intensity == "light":
            response += f"Light intensity is perfect for building consistency and recovery. "
        elif intensity == "moderate":
            response += f"Moderate intensity is ideal for cardiovascular health and fitness gains. "
        elif intensity == "vigorous":
            response += f"Vigorous intensity provides excellent fitness benefits - great work! "
        
        # Energy level feedback
        energy_level = details.get('energy_level')
        if energy_level == "high":
            response += f"It's wonderful that you're feeling energized after your workout! "
        elif energy_level == "low":
            response += f"Feeling tired after exercise is normal, especially if it was challenging. "
        
        # Mood feedback
        mood = details.get('mood')
        if mood == "positive":
            response += f"Your positive mood shows the great mental health benefits of {activity_title.lower()}. "
        elif mood == "tired":
            response += f"Feeling tired but accomplished is a sign of a good workout. "
        elif mood == "negative":
            response += f"Exercise can sometimes be challenging, but you've done something great for your health. "
        
        # Pain feedback
        pain_level = details.get('pain_level')
        if pain_level == "mild":
            response += f"A little soreness is normal, but make sure to rest and recover properly. "
        elif pain_level == "moderate":
            response += f"Moderate pain might indicate you pushed yourself a bit too hard. Consider taking it easier next time. "
        elif pain_level == "severe":
            response += f"Severe pain is concerning. Please rest and consider consulting a healthcare provider if it persists. "
        
        # General encouragement
        response += f"\n\nYour {activity_title.lower()} session provided benefits like {benefits}. "
        response += f"Keep up the great work, and remember to listen to your body as you continue your fitness journey!"
        
        return response
    
    @classmethod
    def get_simple_suggestions(cls, user_history=None):
        """
        Get simple activity suggestions based on common patterns
        Returns a list of 3-5 activity suggestions with reasons
        """
        # Define activity categories for suggestions
        cardio_activities = ['walking', 'cycling', 'swimming', 'dancing', 'hiking']
        strength_activities = ['weight_training', 'bodyweight_training', 'strength_training']
        flexibility_activities = ['yoga', 'pilates', 'stretching', 'tai_chi']
        mindfulness_activities = ['meditation', 'breathing_exercises']
        
        # Simple suggestion logic
        suggestions = []
        
        # Always suggest walking as it's universally beneficial
        suggestions.append({
            'activity': 'walking',
            'reason': 'Great for cardiovascular health and can be done anywhere',
            'category': 'cardio'
        })
        
        # Suggest yoga for flexibility and stress relief
        suggestions.append({
            'activity': 'yoga',
            'reason': 'Improves flexibility, reduces stress, and great for all fitness levels',
            'category': 'flexibility'
        })
        
        # Suggest cycling as a low-impact cardio option
        suggestions.append({
            'activity': 'cycling',
            'reason': 'Excellent cardiovascular workout with low impact on joints',
            'category': 'cardio'
        })
        
        # Suggest meditation for mental wellness
        suggestions.append({
            'activity': 'meditation',
            'reason': 'Reduces stress, improves focus, and can be done daily',
            'category': 'mindfulness'
        })
        
        # If user has some history, suggest complementary activities
        if user_history and len(user_history) > 2:
            # Check if they do mostly cardio
            cardio_count = sum(1 for session in user_history if session.get('activity_type') in cardio_activities)
            if cardio_count > len(user_history) * 0.6:  # More than 60% cardio
                suggestions.append({
                    'activity': 'strength_training',
                    'reason': 'Great complement to your cardio routine for balanced fitness',
                    'category': 'strength'
                })
            else:
                suggestions.append({
                    'activity': 'swimming',
                    'reason': 'Full-body workout that\'s easy on the joints',
                    'category': 'cardio'
                })
        
        return suggestions[:4]  # Return top 4 suggestions
    
    @classmethod
    def extract_completed_activity_details(cls, user_details):
        """
        Extract duration, intensity, energy, mood, and pain from user's response.
        Returns a dict with keys: duration, intensity, energy_level, mood, pain_level
        """
        details_lower = user_details.lower()
        
        # Duration - first try to find exact matches
        duration = None
        duration_patterns = [
            (r'(\d+)\s*(?:hour|hr)', lambda m: f'{m[1]} hour'),
            (r'(\d+)\s*(?:minute|min)', lambda m: f'{m[1]} minutes'),
            (r'spent\s*(\d+)\s*(?:minute|min)', lambda m: f'{m[1]} minutes'),
            (r'spent\s*(\d+)\s*(?:hour|hr)', lambda m: f'{m[1]} hour'),
            (r'for\s*(\d+)\s*(?:minute|min)', lambda m: f'{m[1]} minutes'),
            (r'for\s*(\d+)\s*(?:hour|hr)', lambda m: f'{m[1]} hour'),
            (r'did\s*(\d+)\s*(?:minute|min)', lambda m: f'{m[1]} minutes'),
            (r'did\s*(\d+)\s*(?:hour|hr)', lambda m: f'{m[1]} hour'),
            (r'walked\s*(\d+)\s*(?:minute|min)', lambda m: f'{m[1]} minutes'),
            (r'walked\s*(\d+)\s*(?:hour|hr)', lambda m: f'{m[1]} hour'),
            (r'ran\s*(\d+)\s*(?:minute|min)', lambda m: f'{m[1]} minutes'),
            (r'ran\s*(\d+)\s*(?:hour|hr)', lambda m: f'{m[1]} hour'),
            (r'cycled\s*(\d+)\s*(?:minute|min)', lambda m: f'{m[1]} minutes'),
            (r'cycled\s*(\d+)\s*(?:hour|hr)', lambda m: f'{m[1]} hour'),
            (r'swam\s*(\d+)\s*(?:minute|min)', lambda m: f'{m[1]} minutes'),
            (r'swam\s*(\d+)\s*(?:hour|hr)', lambda m: f'{m[1]} hour'),
            (r'danced\s*(\d+)\s*(?:minute|min)', lambda m: f'{m[1]} minutes'),
            (r'danced\s*(\d+)\s*(?:hour|hr)', lambda m: f'{m[1]} hour'),
            (r'hiked\s*(\d+)\s*(?:minute|min)', lambda m: f'{m[1]} minutes'),
            (r'hiked\s*(\d+)\s*(?:hour|hr)', lambda m: f'{m[1]} hour'),
            (r'exercised\s*(\d+)\s*(?:minute|min)', lambda m: f'{m[1]} minutes'),
            (r'exercised\s*(\d+)\s*(?:hour|hr)', lambda m: f'{m[1]} hour'),
            (r'worked\s*out\s*(\d+)\s*(?:minute|min)', lambda m: f'{m[1]} minutes'),
            (r'worked\s*out\s*(\d+)\s*(?:hour|hr)', lambda m: f'{m[1]} hour')
        ]
        
        import re
        for pattern, format_func in duration_patterns:
            match = re.search(pattern, details_lower)
            if match:
                try:
                    duration = format_func(match)
                    break
                except Exception as e:
                    # print(f"DEBUG: Error formatting duration: {str(e)}")
                    continue
        
        # If no match found, try the keyword approach
        if not duration:
            if any(word in details_lower for word in ['30 minutes', 'half hour', '30 min', '30']):
                duration = '30 minutes'
            elif any(word in details_lower for word in ['1 hour', '60 minutes', 'hour', '60']):
                duration = '1 hour'
            elif any(word in details_lower for word in ['45 minutes', '45 min', '45']):
                duration = '45 minutes'
            elif any(word in details_lower for word in ['40 minutes', '40 min', '40']):
                duration = '40 minutes'
            elif any(word in details_lower for word in ['20 minutes', '20 min', '20']):
                duration = '20 minutes'
            elif any(word in details_lower for word in ['15 minutes', '15 min', '15']):
                duration = '15 minutes'
            elif any(word in details_lower for word in ['10 minutes', '10 min', '10']):
                duration = '10 minutes'
        
        # Intensity
        intensity = None
        if any(word in details_lower for word in ['light', 'easy', 'gentle', 'low']):
            intensity = 'light'
        elif any(word in details_lower for word in ['vigorous', 'intense', 'hard', 'high', 'challenging']):
            intensity = 'vigorous'
        elif 'moderate' in details_lower:
            intensity = 'moderate'
        
        # Energy Level
        energy_level = None
        if any(word in details_lower for word in ['tired', 'exhausted', 'drained','weak', 'low energy', 'fatigued']):
            energy_level = 'low'
        elif any(word in details_lower for word in ['energized', 'boosted', 'energetic', 'high energy', 'great energy', 'amazing energy']):
            energy_level = 'high'
        elif 'good' in details_lower:
            energy_level = 'good'
        
        # Mood
        mood = None
        if any(word in details_lower for word in ['happy', 'great', 'amazing', 'wonderful', 'fantastic', 'excellent', 'good mood']):
            mood = 'positive'
        elif any(word in details_lower for word in ['tired', 'exhausted', 'drained', 'low energy', 'fatigued']):
            mood = 'tired'
        elif any(word in details_lower for word in ['sad', 'down', 'low', 'depressed', 'bad mood']):
            mood = 'negative'
        
        # Pain Level
        pain_level = 'none'
        if any(word in details_lower for word in ['pain', 'hurt', 'sore', 'discomfort', 'ache', 'aching']):
            if any(word in details_lower for word in ['severe', 'bad', 'terrible', 'awful', 'intense pain']):
                pain_level = 'severe'
            elif any(word in details_lower for word in ['moderate', 'medium', 'some pain']):
                pain_level = 'moderate'
            else:
                pain_level = 'mild'
        
        # print(f"DEBUG: Extracted details from message: duration={duration}, intensity={intensity}, energy={energy_level}, mood={mood}, pain={pain_level}")
        
        return {
            'duration': duration,
            'intensity': intensity,
            'energy_level': energy_level,
            'mood': mood,
            'pain_level': pain_level
        }

    @classmethod
    def check_activity_improvement(cls, user_id, activity_type, details):
        """
        Check if the current activity duration is an improvement over previous sessions
        and generate appropriate celebration or motivational message.
        
        Args:
            user_id (str): User identifier
            activity_type (str): Type of activity
            details (dict): Activity details including duration
            
        Returns:
            str: Celebration message if improvement, motivational message if not, or None if can't compare
        """
        try:
            from firebase_admin import firestore
            db = firestore.client()
            
            # print(f"DEBUG: Checking improvement for user {user_id}, activity {activity_type}")
            # Get previous activity sessions for comparison
            previous_sessions = db.collection('activity_sessions')\
                .where('user_id', '==', user_id)\
                .where('activity_type', '==', activity_type)\
                .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                .limit(2)\
                .stream()
            
            sessions_list = list(previous_sessions)
            # print(f"DEBUG: Found {len(sessions_list)} previous sessions")
            
            # If this is the first session or no duration info, no comparison needed
            if not sessions_list:
                # print("DEBUG: No previous sessions found")
                return None
            
            if len(sessions_list) < 2:
                # print("DEBUG: Only one session found - first time doing this activity")
                return f"🎉 Great start with your first {activity_type} session! Keep it up, and we'll track your progress as you continue!"
            
            if not details.get('duration'):
                # print("DEBUG: No duration provided in current session")
                return None
                
            # Get the previous session's duration
            prev_session = sessions_list[1].to_dict()  # Second most recent session
            prev_duration = prev_session.get('duration')
            # print(f"DEBUG: Previous session duration: {prev_duration}")
            
            if not prev_duration:
                # print("DEBUG: No duration in previous session")
                return None
                
            # Extract numeric values from duration strings for comparison
            import re
            
            def extract_minutes(duration_str):
                if not duration_str:
                    return 0
                match = re.search(r'(\d+)', str(duration_str))
                if match:
                    num = int(match.group(1))
                    if 'hour' in duration_str.lower():
                        return num * 60
                    return num
                return 0
            
            current_minutes = extract_minutes(details['duration'])
            previous_minutes = extract_minutes(prev_duration)
            # print(f"DEBUG: Current minutes: {current_minutes}, Previous minutes: {previous_minutes}")
            
            if current_minutes > previous_minutes:
                # Generate celebration message
                increase = current_minutes - previous_minutes
                celebration = (
                    f"🎉 Amazing progress! You've increased your {activity_type} duration by {increase} minutes! "
                    f"This is a fantastic improvement that will help boost your health benefits. Keep up the great work! 💪"
                )
                # print(f"DEBUG: Generating celebration message: {celebration}")
                return celebration
            elif current_minutes < previous_minutes:
                # Generate motivational message
                motivation = (
                    f"Every {activity_type} session counts, no matter the duration! Remember, consistency is more important "
                    f"than duration. Keep showing up for yourself, and you'll build back to longer sessions naturally. 💪"
                )
                # print(f"DEBUG: Generating motivation message: {motivation}")
                return motivation
            else:
                print("DEBUG: Same duration as previous session")
            
            return None
            
        except Exception as e:
            print(f"Error in check_activity_improvement: {str(e)}")
            return None