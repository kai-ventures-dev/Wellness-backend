import pandas as pd
import firebase_admin
from firebase_admin import credentials, firestore
import os
from dotenv import load_dotenv
import logging
from google.oauth2 import service_account

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def initialize_firebase():
    """Initialize Firebase Admin SDK"""
    try:
        # Initialize Firebase Admin SDK with application default credentials
        if not firebase_admin._apps:
            firebase_admin.initialize_app()
        return firestore.client()
    except Exception as e:
        logger.error(f"Error initializing Firebase: {str(e)}")
        raise

def upload_to_firestore(df, db):
    """Upload data from DataFrame to Firestore"""
    collection_ref = db.collection('common_lab_results')
    batch_size = 500
    total_rows = len(df)
    uploaded = 0
    
    try:
        # Process in batches to avoid memory issues
        for i in range(0, total_rows, batch_size):
            batch = db.batch()
            current_batch = df.iloc[i:min(i+batch_size, total_rows)]
            
            for _, row in current_batch.iterrows():
                # Create a document with LOINC_NUM as the document ID
                doc_ref = collection_ref.document(str(row['LOINC_NUM']))
                
                # Prepare the document data
                doc_data = {
                    'LOINC_NUM': str(row['LOINC_NUM']),
                    'LONG_COMMON_NAME': str(row['LONG_COMMON_NAME']),
                    'Basic_Explanation': str(row['Basic Explanation']),
                    'Technical_Explanation': str(row['Technical Explanation'])
                }
                
                batch.set(doc_ref, doc_data)
            
            # Commit the batch
            batch.commit()
            uploaded += len(current_batch)
            logger.info(f"Uploaded {uploaded}/{total_rows} records")
            
    except Exception as e:
        logger.error(f"Error uploading to Firestore: {str(e)}")
        raise

def main():
    try:
        # Load environment variables
        load_dotenv()
        
        # Initialize Firebase
        db = initialize_firebase()
        
        # Read Excel file
        logger.info("Reading Excel file...")
        excel_path = "./data/common_lab_results.xlsx"
        df = pd.read_excel(excel_path)
        
        # Validate required columns
        required_columns = ['LOINC_NUM', 'LONG_COMMON_NAME', 'Basic Explanation', 'Technical Explanation']
        missing_columns = [col for col in required_columns if col not in df.columns]
        
        if missing_columns:
            raise ValueError(f"Missing required columns: {missing_columns}")
        
        # Clean the data
        logger.info("Cleaning data...")
        df = df.fillna('')  # Replace NaN values with empty strings
        
        # Upload to Firestore
        logger.info("Starting upload to Firestore...")
        upload_to_firestore(df, db) 
        
        logger.info("Upload completed successfully!")
        
    except Exception as e:
        logger.error(f"Error in main function: {str(e)}")
        raise

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        logger.error(f"Script failed: {str(e)}")
        exit(1) 