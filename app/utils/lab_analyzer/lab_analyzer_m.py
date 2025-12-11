import os
import logging
from typing import Dict, List, Set, Union
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise ValueError("OPENAI_API_KEY environment variable is not set")

os.environ["OPENAI_API_KEY"] = OPENAI_API_KEY

class LabAnalyzer:
    def __init__(self):
        self.chat_model = ChatOpenAI(
            model_name="gpt-4o-mini",
            temperature=0
        )

        self.lab_template = """You are an experienced medical doctor specializing in laboratory result interpretation and patient care. Analyze the given text and provide a clear, focused assessment.
        Given text to analyze:
        {text}
        Important Analysis Guidelines:

        Scan the ENTIRE text thoroughly from beginning to end for ALL lab results
        Count EVERY laboratory value as a test result and include them ALL in the final output
        For any missing information:

        If LOINC code is missing: Add appropriate LOINC code from standard medical databases
        If reference range is missing: Add standard clinical reference ranges
        If status is missing: Compare value to reference range and add appropriate status


        Multiple instances of the same test may appear in different sections of the text
        For duplicate values of the same test:

        Use the most recent value, or if dates are not available, select the value closest to the reference range
        Remove all duplicates from the final output
        If multiple reference ranges are provided for the same test, use the most commonly accepted range


        Ensure all unique test results are captured, regardless of where they appear in the text

        Then provide your analysis in this EXACT format:
        TEST RESULTS:
        [List ALL unique test results in this format:]
        Test Name | LOINC | Value | Units | Reference Range | Status
        Example: Glucose | 2345-7 | 95 | mg/dL | 70-100 | Normal
        [Include ALL lab values found, adding standard LOINC codes and reference ranges if missing]
        ABNORMAL VALUES:
        [Only abnormal results in this format:]
        Test Name | LOINC | Value | Units | Status
        VITAL SIGNS:
        [Extract any vital signs mentioned in the text, removing duplicates. List each unique vital sign using this format:]
        Name | Value | Units
        Examples:
        Temperature | 98.6 | °F
        Heart Rate | 72 | bpm
        SUMMARY:

        Brief explanation of key findings in simple terms
        What these results mean for your health
        Any immediate concerns requiring attention
        Recommended medications or treatments if needed
        Essential lifestyle/dietary changes if applicable
        When you should get your next check-up

        LOINC REFERENCE:
        [List each test with its LOINC details:]

        Test Name: LOINC - Description
        Example:
        Glucose: 2345-7 - Glucose in Serum/Plasma
        [Add LOINC codes and descriptions for ALL tests, even if not provided in original text]

        If NO laboratory results are found in the text, respond with:
        SUMMARY:

        What the text contains
        Key medical information found (if any)
        Important recommendations

        Note: This is general medical guidance. Please consult your healthcare provider before making any medical decisions."""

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

        self.lab_prompt = ChatPromptTemplate.from_template(self.lab_template)
        self.medical_image_prompt = ChatPromptTemplate.from_template(self.medical_image_template)
        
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

    def analyze_text(self, content: Union[str, List[Dict]], custom_prompt: str = None) -> Dict:
        """
        Analyze lab results and medical images using LangChain with GPT-4
        Returns structured format for easier UI parsing
        
        Args:
            content: The text content to analyze
            custom_prompt: Optional custom prompt to use instead of the default
        """
        try:
            print("\n=== Starting Analysis ===")
            
            if isinstance(content, str):
                print("Processing string content...")
                if custom_prompt:
                    print("Using custom prompt for analysis")
                    # Create a temporary prompt template with the custom prompt
                    custom_template = custom_prompt + """
                    Given text to analyze:
                    {text}
                    """
                    custom_prompt_template = ChatPromptTemplate.from_template(custom_template)
                    custom_chain = custom_prompt_template | self.chat_model | StrOutputParser()
                    result = custom_chain.invoke({"text": content})
                else:
                    print("Using default prompt for analysis")
                    result = self.lab_chain.invoke({"text": content})
                print("GPT response received")
                print("result: ", result)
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
                "vital_signs": [], 
                "summary": [],
                "loinc_reference": [],
                "medical_images": []
            }

            if list(sections.keys()) == ["SUMMARY"]:
                print("Processing summary-only response...")
                structured_response["summary"] = sections["SUMMARY"]
                return {
                    "analysis": structured_response,
                    "status": "success",
                    "type": "summary_only"
                }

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

            if "VITAL SIGNS" in sections:
                print("Processing vital signs...")
                for line in sections["VITAL SIGNS"]:
                    if '|' in line:  # Changed from ':' to '|'
                        parts = [p.strip() for p in line.split('|')]
                        if len(parts) >= 3:
                            structured_response["vital_signs"].append({
                                "name": parts[0],
                                "value": parts[1],
                                "units": parts[2]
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
            error_message = str(e)
            logger.error(f"Error analyzing content: {error_message}")
            
            # Check for token limit error
            if "tokens per min (TPM)" in error_message or "rate_limit_exceeded" in error_message:
                return {
                    "error": "File is too large. Please try uploading a smaller file or splitting your document into smaller parts.",
                    "status": "error",
                    "type": "file_too_large"
                }
            
            # For other errors, return a generic error message
            return {
                "error": f"Failed to analyze content: {error_message}",
                "status": "error"
            }

lab_analyzer = LabAnalyzer() 