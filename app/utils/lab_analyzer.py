import os
import logging
from typing import Dict, List, Set
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from dotenv import load_dotenv
import time
from langchain.text_splitter import RecursiveCharacterTextSplitter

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

        # Initialize text splitter for handling large texts
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=4000,  # Characters per chunk
            chunk_overlap=200,  # Overlap to maintain context
            separators=["\n\n", "\n", " ", ""],
            length_function=len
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

    def merge_analyses(self, analyses: List[str]) -> str:
        """Merge multiple analyses into a single coherent analysis"""
        # Combine all analyses for a final analysis
        combined_text = "\n\n".join(analyses)
        
        # Create a special prompt for merging
        merge_template = """You are a medical lab results analyzer.
        Below are multiple analyses of lab results that need to be merged into a single coherent analysis.
        Remove any duplicates and combine similar findings.

        Previous Analyses:
        {text}

        Provide a single merged analysis in this EXACT format:

        TEST RESULTS:
        Test Name | Value | Units | Reference Range | Status
        [Combine all unique tests, remove duplicates, use most recent values]

        ABNORMAL VALUES:
        Test Name | Value | Units | Status
        [List only unique abnormal values]

        SUMMARY:
        - Combined key findings (remove duplicates)
        - All critical values
        - Overall recommendations"""

        merge_prompt = ChatPromptTemplate.from_template(merge_template)
        merge_chain = merge_prompt | self.chat_model | StrOutputParser()
        
        return merge_chain.invoke({"text": combined_text})

    def analyze_text(self, text: str) -> Dict:
        """
        Analyze lab results text using LangChain with GPT-4
        Handles multiple documents and removes duplicates
        """
        start_time = time.time()
        try:
            print("\n=== Processing Lab Results ===")
            
            # Count tokens in the text (approximate)
            text_length = len(text)
            
            # Only split if text is very large (>6000 tokens approx)
            if text_length > 24000:  # ~4 chars per token
                print("Large text detected, processing in sections...")
                
                # Split by document markers
                documents = text.split("=== Next Document ===")
                documents = [doc.strip() for doc in documents if doc.strip()]
                
                if len(documents) > 1:
                    print(f"Processing {len(documents)} documents...")
                    
                    # Process each document
                    analyses = []
                    for i, doc in enumerate(documents, 1):
                        print(f"Processing document {i}/{len(documents)}...")
                        gpt_start_time = time.time()
                        doc_result = self.chain.invoke({"text": doc})
                        gpt_end_time = time.time()
                        gpt_duration = gpt_end_time - gpt_start_time
                        print(f"🤖 Document {i} Analysis Time: {gpt_duration:.2f} seconds")
                        analyses.append(doc_result)
                    
                    # Merge results
                    print("Merging document analyses...")
                    result = self.merge_analyses(analyses)
                else:
                    # Single large document - split into smaller chunks
                    print("Processing large document in chunks...")
                    chunks = [documents[0][i:i + 20000] for i in range(0, len(documents[0]), 20000)]
                    
                    analyses = []
                    for i, chunk in enumerate(chunks, 1):
                        print(f"Processing chunk {i}/{len(chunks)}...")
                        gpt_start_time = time.time()
                        chunk_result = self.chain.invoke({"text": chunk})
                        gpt_end_time = time.time()
                        gpt_duration = gpt_end_time - gpt_start_time
                        print(f"🤖 Chunk {i} Analysis Time: {gpt_duration:.2f} seconds")
                        analyses.append(chunk_result)
                    
                    # Merge results if we had multiple chunks
                    if len(chunks) > 1:
                        print("Merging chunk analyses...")
                        result = self.merge_analyses(analyses)
                    else:
                        result = analyses[0]
            else:
                # Process normally with GPT-4
                gpt_start_time = time.time()
                result = self.chain.invoke({"text": text})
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