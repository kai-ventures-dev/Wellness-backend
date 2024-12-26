from flask import Blueprint, request, jsonify
from app.utils.file_processor import process_file
from app.utils.lab_analyzer import lab_analyzer
import logging

# Set up logging
logger = logging.getLogger(__name__)

file_bp = Blueprint('file_bp', __name__)

@file_bp.route('/upload', methods=['POST'])
def upload_file():
    try:
        # Check if user_id is provided
        user_id = request.form.get('user_id')
        if not user_id:
            return jsonify({'error': 'User ID is required'}), 400
        
        # Validate user ID format (alphanumeric, 4-10 characters)
        if not user_id.isalnum() or not (4 <= len(user_id) <= 10):
            return jsonify({
                'error': 'Invalid user ID format. Must be 4-10 alphanumeric characters (e.g., "user123", "lab456")'
            }), 400

        # Check if file is provided
        if 'file' not in request.files:
            return jsonify({'error': 'No file provided'}), 400

        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400

        # Process the file
        result = process_file(file, user_id)
        if result.get('error'):
            return jsonify(result), 400

        # Analyze the extracted text if available
        extracted_text = result.get('extracted_text', '')
        if extracted_text:
            analysis_result = lab_analyzer.analyze_text(extracted_text)
            if analysis_result.get('error'):
                logger.error(f"Error analyzing text: {analysis_result['error']}")
                result['analysis_error'] = analysis_result['error']
            else:
                result['analysis'] = analysis_result['analysis']

        return jsonify(result), 200

    except Exception as e:
        logger.error(f"Error processing upload: {str(e)}")
        return jsonify({'error': f'Error processing upload: {str(e)}'}), 500 