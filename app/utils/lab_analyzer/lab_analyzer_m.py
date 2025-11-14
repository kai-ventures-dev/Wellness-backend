import os
import logging
import math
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

        # Smart chunking configuration
        self.CHUNK_SIZE_CHARS = 350000  # ~110k tokens at ~3.2 chars/token
        self.CHUNK_OVERLAP_CHARS = 1000
        self.MAX_TOKENS = 128000  # absolute model limit per request
        self.SAFE_TOKEN_LIMIT = 110000  # stay below to allow for system/prompt tokens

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

    def estimate_tokens(self, text: str) -> int:
        """
        Estimate the number of tokens in a text (rough approximation)
        """
        return int(len(text) / 3.2)  # Match your configuration: 3.2 chars per token

    def validate_token_limit(self, content: Union[str, List[Dict]]) -> Dict:
        """
        Early validation: Check if content exceeds maximum token limit before any processing
        Returns error response if limit exceeded, None if OK to proceed
        """
        try:
            if isinstance(content, str):
                estimated_tokens = self.estimate_tokens(content)
                print(f"🔍 Token validation: {len(content):,} chars (~{estimated_tokens:,} tokens)")
                
                if estimated_tokens > self.MAX_TOKENS:
                    print(f"REJECTED: Content exceeds maximum token limit")
                    return {
                        "error": f"File is too large. Please try uploading a smaller file.",
                        "status": "error",
                        "type": "token_limit_exceeded",
                        "estimated_tokens": estimated_tokens,
                        "max_tokens": self.MAX_TOKENS
                    }
                
                print(f"Token validation passed: {estimated_tokens:,} tokens within limit")
                return None
                
            else:
                # For structured content, check combined lab results
                processed_content = self.process_content(content)
                if processed_content["lab_results"]:
                    combined_lab_text = "\n\n".join(processed_content["lab_results"])
                    estimated_tokens = self.estimate_tokens(combined_lab_text)
                    print(f"�� Token validation (structured): {len(combined_lab_text):,} chars (~{estimated_tokens:,} tokens)")
                    
                    if estimated_tokens > self.MAX_TOKENS:
                        print(f"REJECTED: Structured content exceeds maximum token limit")
                        return {
                            "error": f"File is too large. Please try uploading a smaller file.",
                            "status": "error",
                            "type": "token_limit_exceeded",
                            "estimated_tokens": estimated_tokens,
                            "max_tokens": self.MAX_TOKENS
                        }
                    
                    print(f"Token validation passed: tokens within limit")
                
                return None
                
        except Exception as e:
            logger.error(f"Error in token validation: {str(e)}")
            return {
                "error": f"Error validating file size: {str(e)}",
                "status": "error",
                "type": "validation_error"
            }

    def smart_chunk_text(self, text: str) -> List[str]:
        """
        Smart chunking: Divide text into chunks that respect the token limit
        Each chunk will stay well under the token limit for safe processing
        """
        text_length = len(text)
        estimated_tokens = self.estimate_tokens(text)
        
        # If text is smaller than safe token limit, return as single chunk
        if estimated_tokens <= self.SAFE_TOKEN_LIMIT:
            return [text]
        
        # Calculate number of chunks needed to stay under token limit
        num_chunks = math.ceil(estimated_tokens / self.SAFE_TOKEN_LIMIT)
        chunk_size = math.ceil(text_length / num_chunks)
        
        print(f"Token-Aware Chunking: {text_length:,} chars (~{estimated_tokens:,} tokens) → {num_chunks} chunks of ~{chunk_size:,} chars each")
        print(f"Token Limit: {self.MAX_TOKENS:,} max, {self.SAFE_TOKEN_LIMIT:,} safe per chunk")
        
        chunks = []
        start = 0
        
        for i in range(num_chunks):
            end = min(start + chunk_size, text_length)
            
            # Try to break at sentence boundary for better context
            if end < text_length:
                # Look for sentence endings within 500 characters of the target end
                search_start = max(end - 500, start + chunk_size - 1000)
                for j in range(end, search_start, -1):
                    if text[j] in '.!?\n':
                        end = j + 1
                        break
            
            chunk = text[start:end].strip()
            if chunk:
                chunk_tokens = self.estimate_tokens(chunk)
                chunks.append(chunk)
            
            start = end
            
            # Small overlap to maintain context between chunks
            if start < text_length and i < num_chunks - 1:
                start = max(0, start - self.CHUNK_OVERLAP_CHARS)
        
        return chunks

    def analyze_chunk(self, chunk: str, chunk_num: int, total_chunks: int, custom_prompt: str = None) -> Dict:
        """
        Analyze a single chunk of text with token limit validation
        """
        try:
            chunk_tokens = self.estimate_tokens(chunk)
            print(f"Processing chunk {chunk_num}/{total_chunks} ({len(chunk):,} chars, ~{chunk_tokens:,} tokens)...")
            
            # Validate token count before processing
            if chunk_tokens > self.MAX_TOKENS:
                error_msg = f"Chunk {chunk_num} exceeds token limit: {chunk_tokens:,} > {self.MAX_TOKENS:,}"
                print(f"{error_msg}")
                return {
                    "analysis": {
                        "test_results": [],
                        "abnormal_values": [],
                        "vital_signs": [],
                        "summary": [error_msg],
                        "loinc_reference": []
                    },
                    "status": "error",
                    "type": "token_limit_exceeded"
                }
            
            if custom_prompt:
                # Add chunk context to custom prompt
                enhanced_prompt = f"{custom_prompt}\n\nThis is chunk {chunk_num} of {total_chunks} from a large document.\n\nText to analyze:\n{{text}}"
                custom_prompt_template = ChatPromptTemplate.from_template(enhanced_prompt)
                custom_chain = custom_prompt_template | self.chat_model | StrOutputParser()
                result = custom_chain.invoke({"text": chunk})
            else:
                # Add chunk context to default prompt
                chunk_context = f"\n\nNOTE: This is chunk {chunk_num} of {total_chunks} from a large document. Focus on extracting ALL lab results from this section."
                enhanced_template = self.lab_template + chunk_context
                enhanced_prompt = ChatPromptTemplate.from_template(enhanced_template)
                enhanced_chain = enhanced_prompt | self.chat_model | StrOutputParser()
                result = enhanced_chain.invoke({"text": chunk})
            
            print(f"Chunk {chunk_num}/{total_chunks} completed (tokens: ~{chunk_tokens:,})")
            return self._parse_analysis_result(result)
            
        except Exception as e:
            logger.error(f"Error analyzing chunk {chunk_num}: {str(e)}")
            return {
                "analysis": {
                    "test_results": [],
                    "abnormal_values": [],
                    "vital_signs": [],
                    "summary": [f"Error processing chunk {chunk_num}: {str(e)}"],
                    "loinc_reference": []
                },
                "status": "error",
                "type": "chunk_error"
            }

    def combine_chunk_results(self, chunk_results: List[Dict]) -> Dict:
        """
        Combine results from multiple chunks, removing duplicates and maintaining quality
        """
        print("Combining results from all chunks...")
        
        combined = {
            "test_results": [],
            "abnormal_values": [],
            "vital_signs": [],
            "summary": ["Analysis completed using token-aware chunking for optimal performance."],
            "loinc_reference": []
        }
        
        seen_tests = set()
        seen_vitals = set()
        seen_loinc = set()
        
        successful_chunks = 0
        
        for i, chunk_result in enumerate(chunk_results):
            if chunk_result.get("status") != "success":
                continue
                
            successful_chunks += 1
            analysis = chunk_result.get("analysis", {})
            
            # Combine test results (remove duplicates)
            for test in analysis.get("test_results", []):
                test_key = f"{test.get('name', '')}_{test.get('value', '')}_{test.get('units', '')}"
                if test_key not in seen_tests:
                    combined["test_results"].append(test)
                    seen_tests.add(test_key)
            
            # Combine abnormal values
            for abnormal in analysis.get("abnormal_values", []):
                test_key = f"{abnormal.get('name', '')}_{abnormal.get('value', '')}_{abnormal.get('units', '')}"
                if test_key not in seen_tests:
                    combined["abnormal_values"].append(abnormal)
                    seen_tests.add(test_key)
            
            # Combine vital signs (remove duplicates)
            for vital in analysis.get("vital_signs", []):
                vital_key = f"{vital.get('name', '')}_{vital.get('value', '')}"
                if vital_key not in seen_vitals:
                    combined["vital_signs"].append(vital)
                    seen_vitals.add(vital_key)
            
            # Combine LOINC references (remove duplicates)
            for loinc in analysis.get("loinc_reference", []):
                if loinc not in seen_loinc:
                    combined["loinc_reference"].append(loinc)
                    seen_loinc.add(loinc)
            
            # Use the most comprehensive summary
            if analysis.get("summary") and len(analysis["summary"]) > len(combined["summary"]):
                combined["summary"] = analysis["summary"]
        
        print(f"Combined {successful_chunks} chunks: {len(combined['test_results'])} tests, {len(combined['abnormal_values'])} abnormal, {len(combined['vital_signs'])} vitals")
        return combined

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
            
            # EARLY VALIDATION: Check token limit before any processing
            validation_result = self.validate_token_limit(content)
            if validation_result:
                print("File rejected due to token limit - stopping processing")
                return validation_result
            
            if isinstance(content, str):
                estimated_tokens = self.estimate_tokens(content)
                print(f"Processing string content: {len(content):,} characters (~{estimated_tokens:,} tokens)")
                
                # Check if content needs chunking based on token limit
                if estimated_tokens > self.SAFE_TOKEN_LIMIT:
                    print(f"Large content detected ({estimated_tokens:,} tokens), using token-aware chunking...")
                    return self._analyze_large_content(content, custom_prompt)
                
                # Process normally for smaller content
                if custom_prompt:
                    print("Using custom prompt for analysis")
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
                
                return self._parse_analysis_result(result)
            else:
                print("Processing structured content...")
                processed_content = self.process_content(content)
                final_analysis = []

                if processed_content["lab_results"]:
                    print("Analyzing lab results...")
                    combined_lab_text = "\n\n".join(processed_content["lab_results"])
                    estimated_tokens = self.estimate_tokens(combined_lab_text)
                    
                    # Check if combined text needs chunking
                    if estimated_tokens > self.SAFE_TOKEN_LIMIT:
                        print(f"Large lab results detected ({estimated_tokens:,} tokens), using token-aware chunking...")
                        lab_analysis = self._analyze_large_content(combined_lab_text, custom_prompt)
                    else:
                        lab_analysis = self.lab_chain.invoke({"text": combined_lab_text})
                        lab_analysis = self._parse_analysis_result(lab_analysis)
                    
                    final_analysis.append(lab_analysis)
                    print("Lab results analysis complete")

                if processed_content["medical_images"]:
                    print("Analyzing medical images...")
                    combined_image_text = "\n\n".join(processed_content["medical_images"])
                    image_analysis = self.medical_image_chain.invoke({"text": combined_image_text})
                    final_analysis.append(image_analysis)
                    print("Medical images analysis complete")

                # Combine results from structured content
                if len(final_analysis) == 1:
                    return final_analysis[0]
                else:
                    # Combine multiple analyses
                    combined_result = self.combine_chunk_results(final_analysis)
                    return {
                        "analysis": combined_result,
                        "status": "success",
                        "type": "combined_analysis"
                    }

        except Exception as e:
            error_message = str(e)
            logger.error(f"Error analyzing content: {error_message}")
            
            # Check for token limit error
            if "tokens per min (TPM)" in error_message or "rate_limit_exceeded" in error_message:
                return {
                    "error": f"Token limit exceeded. Maximum allowed: {self.MAX_TOKENS:,} tokens. Please try uploading a smaller file or splitting your document into smaller parts.",
                    "status": "error",
                    "type": "file_too_large"
                }
            
            # For other errors, return a generic error message
            return {
                "error": f"Failed to analyze content: {error_message}",
                "status": "error"
            }

    def _analyze_large_content(self, content: str, custom_prompt: str = None) -> Dict:
        """
        Handle large content by token-aware chunking to respect the token limit
        """
        try:
            print("Token-aware chunking large content...")
            chunks = self.smart_chunk_text(content)
            total_chunks = len(chunks)
            
            print(f"Processing {total_chunks} chunks to stay within {self.MAX_TOKENS:,} token limit...")
            
            chunk_results = []
            for i, chunk in enumerate(chunks):
                try:
                    result = self.analyze_chunk(chunk, i + 1, total_chunks, custom_prompt)
                    chunk_results.append(result)
                except Exception as e:
                    print(f"Error processing chunk {i+1}: {str(e)}")
                    # Add empty result to maintain chunk order
                    chunk_results.append({
                        "analysis": {
                            "test_results": [],
                            "abnormal_values": [],
                            "vital_signs": [],
                            "summary": [f"Error processing chunk {i+1}: {str(e)}"],
                            "loinc_reference": []
                        },
                        "status": "error",
                        "type": "chunk_error"
                    })
                    continue
            
            if not chunk_results:
                return {
                    "error": "Failed to process any chunks of the document",
                    "status": "error",
                    "type": "chunking_failed"
                }
            
            # Combine results from all chunks
            print("Combining results from all chunks...")
            combined_result = self.combine_chunk_results(chunk_results)
            
            return {
                "analysis": combined_result,
                "status": "success",
                "type": "chunked_analysis",
                "chunks_processed": total_chunks,
                "token_limit": self.MAX_TOKENS
            }
            
        except Exception as e:
            logger.error(f"Error in large content analysis: {str(e)}")
            return {
                "error": f"Failed to process large document: {str(e)}",
                "status": "error",
                "type": "chunking_error"
            }

    def _parse_analysis_result(self, result: str) -> Dict:
        """
        Parse the analysis result into structured format
        """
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

lab_analyzer = LabAnalyzer()