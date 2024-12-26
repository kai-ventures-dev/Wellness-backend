import os
import logging
from typing import Dict, List, Set
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
# from langchain.chains import LLMChain
from langchain_core.output_parsers import StrOutputParser
from dotenv import load_dotenv
import time

# Load environment variables
load_dotenv()

# Set up logging
logger = logging.getLogger(__name__)

# Load OpenAI API key from environment
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise ValueError("OPENAI_API_KEY environment variable is not set")

# Set OpenAI API key for LangChain
os.environ["OPENAI_API_KEY"] = OPENAI_API_KEY

class LabAnalyzer:
    def __init__(self):
        # Initialize the ChatGPT model
        self.chat_model = ChatOpenAI(
            model_name="gpt-4",
            temperature=0
        )

        # Create the chat prompt template
        template = """You are a medical lab results analyzer.
        Analyze these lab results and extract key information.
        If you find duplicate test results across different documents, use the most recent or most complete result.
        Combine similar findings in the summary.

        Here are the lab results to analyze:
        {text}

        Provide the analysis in this EXACT format (even if some sections are empty, include the headers):

        TEST RESULTS:
        Test Name | Value | Units | Reference Range | Status
        [List each test on a new line with | separator. Remove duplicates and use most recent/complete result]

        ABNORMAL VALUES:
        Test Name | Value | Units | Status
        [List only the abnormal tests in the same format, without duplicates]

        SUMMARY:
        - Key findings (bullet points, combine similar findings)
        - Critical values if any
        - Recommendations based on all documents

        Note: Always include the section headers (TEST RESULTS:, ABNORMAL VALUES:, SUMMARY:) even if a section has no data.
        For TEST RESULTS, list ALL test results found in ANY of the documents.
        For multiple instances of the same test, use the most recent or most complete result."""

        self.prompt = ChatPromptTemplate.from_template(template)
        
        # Create the chain
        self.chain = self.prompt | self.chat_model | StrOutputParser()

    def analyze_text(self, text: str) -> Dict:
        """
        Analyze lab results text using LangChain with GPT-4
        Handles multiple documents and removes duplicates
        """
        start_time = time.time()
        try:
            print("\n=== Processing Lab Results ===")
            # Run the chain to get initial analysis
            gpt_start_time = time.time()
            result = self.chain.invoke({"text":text})
            gpt_end_time = time.time()
            gpt_duration = gpt_end_time - gpt_start_time
            print(f"🤖 GPT Analysis Time: {gpt_duration:.2f} seconds")
            print("✅ Analysis completed")
            
            end_time = time.time()
            total_duration = end_time - start_time
            print(f"⏱️ Total Processing Time: {total_duration:.2f} seconds")
            print("=== Processing Complete ===\n")
            
            return {
                "analysis": result,
                "status": "success"
            }
            
        except Exception as e:
            end_time = time.time()
            duration = end_time - start_time
            print(f"❌ Error analyzing lab results: {str(e)}")
            print(f"⏱️ Total Processing Time (failed): {duration:.2f} seconds")
            return {
                "error": f"Failed to analyze lab results: {str(e)}",
                "status": "error"
            }

# Initialize lab analyzer
lab_analyzer = LabAnalyzer() 