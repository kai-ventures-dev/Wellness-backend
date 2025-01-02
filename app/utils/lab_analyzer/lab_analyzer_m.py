import os
import logging
from typing import Dict, List, Set, Union
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from dotenv import load_dotenv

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

        # Create the chat prompt template for lab results
        self.lab_template = """You are a medical lab results analyzer with expertise in LOINC codes.
        First, determine if the text contains valid laboratory test results.
        
        Here is the text to analyze:
        {text}

        If the text contains valid laboratory test results, provide your analysis in this EXACT format with all sections:

        TEST RESULTS:
        [Format each test result exactly like this example:]
        Glucose | 2345-7 | 95 | mg/dL | 70-100 | Normal
        Hemoglobin | 718-7 | 14.2 | g/dL | 12-16 | Normal
        [Continue with all tests, one per line]

        ABNORMAL VALUES:
        [List only abnormal results in same format:]
        Test Name | LOINC | Value | Units | Status

        SUMMARY:
        - Key findings in bullet points
        - Critical values if any
        - Recommendations

        LOINC REFERENCE:
        [List each test with its LOINC details:]
        - Glucose: 2345-7 - Glucose in Serum/Plasma
        - Hemoglobin: 718-7 - Hemoglobin in Blood
        [Continue for all tests mentioned]

        However, if the text does NOT contain valid laboratory test results, respond ONLY with:

        SUMMARY:
        - Brief description of what the text contains
        - Key medical information found (if any)
        - Recommendations (if applicable)
        """

        # Create the chat prompt template for medical images
        self.medical_image_template = """You are a medical image analyzer.
        Analyze this medical image description and provide a structured summary.

        Here is the image description to analyze:
        {text}

        Provide the analysis in this EXACT format:

        FINDINGS:
        - [List key findings in bullet points]

        IMPRESSION:
        - [Provide overall impression and potential implications]

        RECOMMENDATIONS:
        - [List any recommended follow-up actions if applicable]"""

        # Create the prompts
        self.lab_prompt = ChatPromptTemplate.from_template(self.lab_template)
        self.medical_image_prompt = ChatPromptTemplate.from_template(self.medical_image_template)
        
        # Create the chains
        self.lab_chain = self.lab_prompt | self.chat_model | StrOutputParser()
        self.medical_image_chain = self.medical_image_prompt | self.chat_model | StrOutputParser()

    def process_content(self, content: List[Dict]) -> Dict[str, List]:
        """
        Process and categorize different types of content from OCR results
        """
        lab_results_text = []
        medical_images_text = []
        other_content = []

        for item in content:
            if item.get("type") == "lab_results":
                lab_results_text.append(item["content"])
            elif item.get("type") == "medical":
                medical_images_text.append(item["content"])
            else:
                other_content.append(item)

        return {
            "lab_results": lab_results_text,
            "medical_images": medical_images_text,
            "other": other_content
        }

    def analyze_text(self, content: Union[str, List[Dict]]) -> Dict:
        """
        Analyze lab results and medical images using LangChain with GPT-4
        Returns structured format for easier UI parsing
        """
        try:
            print("\n=== Starting Analysis ===")
            
            if isinstance(content, str):
                print("Processing string content...")
                result = self.lab_chain.invoke({"text": content})
                print("GPT response received")
            else:
                print("Processing structured content...")
                processed_content = self.process_content(content)
                final_analysis = []

                if processed_content["lab_results"]:
                    print("Analyzing lab results...")
                    combined_lab_text = "\n\n".join(processed_content["lab_results"])
                    lab_analysis = self.lab_chain.invoke({"text": combined_lab_text})
                    final_analysis.append(lab_analysis)
                    print("Lab results analysis complete")

                if processed_content["medical_images"]:
                    print("Analyzing medical images...")
                    combined_image_text = "\n\n".join(processed_content["medical_images"])
                    image_analysis = self.medical_image_chain.invoke({"text": combined_image_text})
                    final_analysis.append(image_analysis)
                    print("Medical images analysis complete")

                result = "\n\n".join(final_analysis)

            print("Parsing sections...")
            sections = {}
            current_section = None
            current_content = []
            
            for line in result.split('\n'):
                line = line.strip()
                if not line:
                    continue
                    
                if line.endswith(':'):
                    if current_section and current_content:
                        sections[current_section] = current_content
                    current_section = line[:-1]  # Remove the colon
                    current_content = []
                else:
                    current_content.append(line)
            
            if current_section and current_content:
                sections[current_section] = current_content

            print("Creating structured response...")
            structured_response = {
                "test_results": [],
                "abnormal_values": [],
                "summary": [],
                "loinc_reference": [],
                "medical_images": []
            }

            # Check if we only have a summary
            if list(sections.keys()) == ["SUMMARY"]:
                print("Processing summary-only response...")
                structured_response["summary"] = sections["SUMMARY"]
                return {
                    "analysis": structured_response,
                    "status": "success",
                    "type": "summary_only"
                }

            # Process full lab results if present
            if "TEST RESULTS" in sections:
                print("Processing test results...")
                for line in sections["TEST RESULTS"]:
                    if '|' in line:
                        parts = [p.strip() for p in line.split('|')]
                        if len(parts) >= 6:
                            structured_response["test_results"].append({
                                "name": parts[0],
                                "loinc": parts[1],
                                "value": parts[2],
                                "units": parts[3],
                                "range": parts[4],
                                "status": parts[5]
                            })

            if "ABNORMAL VALUES" in sections:
                print("Processing abnormal values...")
                for line in sections["ABNORMAL VALUES"]:
                    if '|' in line:
                        parts = [p.strip() for p in line.split('|')]
                        if len(parts) >= 5:
                            structured_response["abnormal_values"].append({
                                "name": parts[0],
                                "loinc": parts[1],
                                "value": parts[2],
                                "units": parts[3],
                                "status": parts[4]
                            })

            if "SUMMARY" in sections:
                structured_response["summary"] = sections["SUMMARY"]

            if "LOINC REFERENCE" in sections:
                structured_response["loinc_reference"] = sections["LOINC REFERENCE"]

            print("Analysis complete, returning response...")
            return {
                "analysis": structured_response,
                "status": "success",
                "type": "full_analysis"
            }

        except Exception as e:
            logger.error(f"Error analyzing content: {str(e)}")
            print(f"Error during analysis: {str(e)}")
            return {
                "error": f"Failed to analyze content: {str(e)}",
                "status": "error"
            }

# Initialize lab analyzer
lab_analyzer = LabAnalyzer() 