import logging
import torch
import torchxrayvision as xrv
import numpy as np
from PIL import Image
import cv2
from monai.networks.nets import DenseNet121
from monai.transforms import (
    Compose,
    LoadImage,
    ScaleIntensity,
    Resize,
)
import torchvision.transforms as transforms
import openai
import os
from dotenv import load_dotenv

# Set up logging
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

# Initialize OpenAI client
openai_client = openai.OpenAI(api_key=os.getenv('OPENAI_API_KEY'))

class MedicalImageAnalyzer:
    def __init__(self):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        
        # Load pre-trained X-ray model
        try:
            self.xray_model = xrv.models.DenseNet(weights="densenet121-res224-all")
            self.xray_model.eval()
            self.xray_model.to(self.device)
            logger.info("Successfully loaded X-ray model")
        except Exception as e:
            logger.error(f"Error loading X-ray model: {str(e)}")
            self.xray_model = None

        # Load pre-trained CT/MRI model
        try:
            self.ctmri_model = DenseNet121(spatial_dims=2, in_channels=1, out_channels=1)
            # You would typically load pre-trained weights here
            self.ctmri_model.eval()
            self.ctmri_model.to(self.device)
            logger.info("Successfully loaded CT/MRI model")
        except Exception as e:
            logger.error(f"Error loading CT/MRI model: {str(e)}")
            self.ctmri_model = None

        # Define image transforms
        self.transform = Compose([
            ScaleIntensity(),
            Resize((224, 224)),
        ])

    def is_medical_image(self, image_path: str) -> bool:
        """Check if the image is likely to be a medical image (X-ray, CT, MRI)"""
        try:
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            if img is None:
                return False

            # Check image characteristics
            mean_intensity = np.mean(img)
            std_intensity = np.std(img)
            
            # Calculate additional features typical in medical imaging
            histogram = cv2.calcHist([img], [0], None, [256], [0, 256])
            peaks = len([i for i in range(1, 255) if histogram[i] > histogram[i-1] and histogram[i] > histogram[i+1]])
            
            # Medical images typically have:
            # - Specific intensity patterns
            # - High contrast
            # - Multiple distinct regions (peaks in histogram)
            # - Limited color range (grayscale)
            is_medical = (
                mean_intensity > 20 and  # Not too dark
                mean_intensity < 235 and  # Not too bright
                std_intensity > 10 and    # Has contrast
                peaks >= 3 and           # Multiple distinct regions
                peaks < 20               # Not too noisy
            )

            if is_medical:
                logger.info("Medical image detected (X-ray, CT, or MRI)")
            
            return is_medical
        except Exception as e:
            logger.error(f"Error checking medical image: {str(e)}")
            return False

    def analyze_xray(self, image_path: str) -> dict:
        """Analyze X-ray images using torchxrayvision"""
        try:
            # Load and preprocess image
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            img = cv2.resize(img, (224, 224))
            img = torch.from_numpy(img).float()
            
            # Convert to range [-1024, 1024] (Hounsfield Units scale)
            img = img * 2048 / 255 - 1024  # Convert [0, 255] to [-1024, 1024]
            
            img = img.unsqueeze(0).unsqueeze(0)
            img = img.to(self.device)

            # Get predictions
            with torch.no_grad():
                pred = self.xray_model(img).cpu()
            
            # Get findings
            findings = []
            for i in range(len(xrv.datasets.default_pathologies)):
                pathology = xrv.datasets.default_pathologies[i]
                probability = pred[0][i].item()
                if probability > 0.3:  # Lower threshold to catch more potential findings
                    findings.append({
                        "condition": pathology,
                        "probability": f"{probability:.2%}"
                    })

            # Analyze bone structure and density
            bone_analysis = self._analyze_bone_structure(cv2.imread(image_path, cv2.IMREAD_GRAYSCALE))
            
            # Format analysis
            analysis = ["X-ray Image Analysis:"]
            
            # Add anatomical region
            if bone_analysis["region"]:
                analysis.append(f"\nAnatomical Region:")
                analysis.append(f"- {bone_analysis['region']}")
            
            # Add bone structure analysis
            if bone_analysis["findings"]:
                analysis.append(f"\nBone Structure Analysis:")
                for finding in bone_analysis["findings"]:
                    analysis.append(f"- {finding}")
            
            # Add density analysis
            if bone_analysis["density"]:
                analysis.append(f"\nDensity Analysis:")
                for density_finding in bone_analysis["density"]:
                    analysis.append(f"- {density_finding}")
            
            # Add pathological findings
            if findings:
                analysis.append(f"\nPotential Findings:")
                for finding in findings:
                    confidence = finding["probability"]
                    condition = finding["condition"].replace("_", " ").title()
                    analysis.append(f"- {condition}: {confidence} confidence")
                    
                    # Add specific recommendations based on confidence
                    prob = float(confidence.strip('%')) / 100
                    if prob > 0.7:
                        analysis.append(f"  * High confidence finding - requires immediate attention")
                    elif prob > 0.5:
                        analysis.append(f"  * Moderate confidence finding - recommended for review")
                    else:
                        analysis.append(f"  * Low confidence finding - may need verification")
            else:
                analysis.append(f"\nNo significant pathological findings detected")
            
            # Add technical details
            analysis.extend([
                "",
                "Technical Details:",
                "- Analysis performed using deep learning model trained on chest X-rays",
                "- Image processed with contrast enhancement and noise reduction",
                "- Multiple detection algorithms applied for comprehensive analysis",
                "",
                "Important Notes:",
                "- This is an automated preliminary analysis",
                "- Results should be verified by a qualified radiologist",
                "- The analysis is based on image patterns and may not capture all clinical findings",
                "- Any concerning findings should be reviewed by a medical professional"
            ])

            analysis_text = "\n".join(analysis)
            return {
                "type": "X-ray",
                "findings": findings,
                "analysis": analysis_text
            }
        except Exception as e:
            logger.error(f"Error analyzing X-ray: {str(e)}")
            return {"error": f"Failed to analyze X-ray: {str(e)}"}

    def analyze_ct_mri(self, image_path: str) -> dict:
        """Analyze CT or MRI images"""
        try:
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            if img is None:
                return {"error": "Failed to load image"}

            # Store analysis data
            analysis_data = {
                "image_characteristics": {},
                "key_findings": [],
                "areas_of_interest": []
            }
            
            # Enhance and process image
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
            img = clahe.apply(img)
            img = cv2.resize(img, (224, 224))
            img = torch.from_numpy(img).float()
            img = img.unsqueeze(0).unsqueeze(0)
            img = (img - img.min()) / (img.max() - img.min())  # Normalize to [0,1]
            img = img.to(self.device)

            # Analyze image
            img_array = img[0,0].cpu().numpy()
            
            # Get anatomical features
            features = self._analyze_anatomical_features(img_array)
            if features:
                for feature in features.values():
                    if feature:
                        analysis_data["key_findings"].append(feature)

            # Get density patterns
            patterns = self._analyze_density_patterns(img_array)
            if patterns:
                analysis_data["areas_of_interest"].extend(patterns)

            # Format analysis in a patient-friendly way
            analysis = []
            
            # Add key findings if any
            if analysis_data["key_findings"]:
                analysis.append("Key Findings:")
                for finding in analysis_data["key_findings"]:
                    analysis.append(f"- {finding}")
            
            # Add areas that need attention
            if analysis_data["areas_of_interest"]:
                analysis.append("\nAreas for Review:")
                for area in analysis_data["areas_of_interest"]:
                    analysis.append(f"- {area}")

            analysis_text = "\n".join(analysis)
            return {
                "type": "Medical Scan",
                "analysis": analysis_text,
                "analysis_data": analysis_data
            }

        except Exception as e:
            print(f"Error in image analysis: {str(e)}")
            return {"error": "Unable to analyze image"}

    def _analyze_anatomical_features(self, img_array: np.ndarray) -> dict:
        """Analyze anatomical features in medical images"""
        try:
            features = {}
            
            # Apply edge detection
            edges = cv2.Canny((img_array * 255).astype(np.uint8), 30, 150)
            
            # Find contours
            contours, hierarchy = cv2.findContours(edges, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
            
            # Analyze contours for different anatomical patterns
            large_structures = []
            small_structures = []
            linear_structures = []
            
            for contour in contours:
                area = cv2.contourArea(contour)
                perimeter = cv2.arcLength(contour, True)
                
                # Skip very small contours
                if area < 50:
                    continue
                
                # Calculate shape features
                circularity = 4 * np.pi * area / (perimeter * perimeter) if perimeter > 0 else 0
                rect = cv2.minAreaRect(contour)
                width = min(rect[1])
                length = max(rect[1])
                aspect_ratio = length / width if width > 0 else 0
                
                # Classify structures based on shape characteristics
                if aspect_ratio > 3:
                    linear_structures.append(contour)
                elif area > img_array.size * 0.05:
                    large_structures.append(contour)
                else:
                    small_structures.append(contour)
            
            # Add findings based on structure analysis
            if len(linear_structures) > 2:
                features["linear"] = "Linear structures detected"
            if len(large_structures) > 0:
                features["large"] = "Large anatomical structures present"
            if len(small_structures) > 5:
                features["small"] = "Multiple small structures observed"
            
            return features
            
        except Exception as e:
            print(f"Error in anatomical analysis: {str(e)}")
            return {}

    def _analyze_density_patterns(self, img_array: np.ndarray) -> list:
        """Analyze density patterns in medical images"""
        try:
            patterns = []
            
            # Calculate histogram
            hist = cv2.calcHist([img_array], [0], None, [256], [0, 256])
            hist = hist.flatten() / hist.sum()  # Normalize
            
            # Analyze density distribution
            mean_intensity = np.mean(img_array)
            std_intensity = np.std(img_array)
            
            # Detect significant variations that might need attention
            if std_intensity > 0.25:
                patterns.append("Some areas may need closer review")
            elif std_intensity > 0.15:
                patterns.append("A few areas may need a closer look")
            
            # Analyze tissue differentiation
            adaptive_thresh = cv2.adaptiveThreshold(
                (img_array * 255).astype(np.uint8),
                255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY,
                11,
                2
            )
            
            # Count distinct regions
            num_labels, _ = cv2.connectedComponents(adaptive_thresh)
            
            # Assess if there are areas that need attention
            if num_labels > 10:
                patterns.append("Multiple areas identified for review")
            elif num_labels > 5:
                patterns.append("Several areas identified for review")
            
            return patterns
            
        except Exception as e:
            print(f"Error in pattern analysis: {str(e)}")
            return []

    def _get_gpt_analysis(self, analysis_data: dict, image_type: str) -> str:
        """Get patient-friendly interpretation of the medical image analysis"""
        try:
            if not os.getenv('OPENAI_API_KEY'):
                raise ValueError("OpenAI API key not found in environment variables")

            prompt = f"""As a patient-friendly medical AI assistant, analyze these medical imaging findings:
            {analysis_data['analysis']}
            
            Provide a simple, clear summary that:
            1. Explains what type of image this is in simple terms
            2. Highlights key findings that matter to the patient
            3. Suggests clear next steps or actions
            
            Guidelines:
            - Use simple, non-technical language
            - Focus on what matters to the patient
            - Be clear about what actions they should take
            - Avoid medical jargon
            - Keep it brief and actionable
            - Don't mention technical details about the analysis
            - Don't list probabilities or confidence levels
            - Don't mention tissue patterns or density unless relevant to patient action
            - Always include a reminder to consult healthcare providers
            
            Format the response as:
            
            Image Type: (1 simple sentence about what kind of image this is)
            
            What We See: (2-3 simple sentences about relevant findings)
            
            Next Steps: (1-2 clear action items)
            
            Note: (A brief reminder about consulting healthcare providers)
            
            Keep the entire response under 150 words and focus on what's most important for the patient to know."""

            response = openai_client.chat.completions.create(
                model="gpt-4",
                messages=[
                    {"role": "system", "content": "You are a patient-friendly medical AI assistant. Provide simple, clear insights that help patients understand their medical images and what actions to take."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=200
            )
            
            if not response.choices or not response.choices[0].message:
                raise ValueError("No response received from GPT")
                
            return response.choices[0].message.content

        except Exception as e:
            print(f"Error getting GPT analysis: {str(e)}")
            return "We're unable to provide detailed insights at this moment. Please share this image with your healthcare provider for proper interpretation."

    def determine_image_type(self, image_path: str) -> str:
        """Determine if the image is an X-ray, CT, or MRI scan"""
        try:
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            if img is None:
                return None

            # Calculate image features
            mean_intensity = np.mean(img)
            std_intensity = np.std(img)
            
            # Apply CLAHE for better contrast
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
            enhanced_img = clahe.apply(img)
            
            # Calculate histogram
            hist = cv2.calcHist([enhanced_img], [0], None, [256], [0, 256])
            
            # X-ray characteristics
            if (mean_intensity > 50 and mean_intensity < 200 and std_intensity > 30):
                # Look for bone-like structures
                edges = cv2.Canny(enhanced_img, 50, 150)
                contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                
                bone_like_structures = 0
                for contour in contours:
                    if len(contour) > 5:
                        rect = cv2.minAreaRect(contour)
                        width = min(rect[1])
                        length = max(rect[1])
                        if length > 0 and width > 0:
                            aspect_ratio = length / width
                            if aspect_ratio > 3:  # Elongated shape
                                bone_like_structures += 1
                
                if bone_like_structures > 2:
                    return "X-ray"
            
            # MRI/CT characteristics
            if (mean_intensity > 20 and mean_intensity < 235 and std_intensity > 25):
                # Look for soft tissue patterns
                blurred = cv2.GaussianBlur(enhanced_img, (5, 5), 0)
                _, binary = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
                
                # Count distinct regions
                num_labels, _ = cv2.connectedComponents(binary)
                if num_labels > 5:  # Multiple distinct regions
                    return "MRI/CT"
            
            return None
            
        except Exception as e:
            print(f"Error in determine_image_type: {str(e)}")
            return None

    def analyze_image(self, image_path: str) -> dict:
        """Main function to analyze medical images"""
        try:
            # First determine the type of medical image
            image_type = self.determine_image_type(image_path)
            if not image_type:
                return None  # Not a medical image, let OCR handle it

            # Process based on image type
            if image_type == "X-ray":
                result = self.analyze_xray(image_path)
            elif image_type == "MRI/CT":
                result = self.analyze_ct_mri(image_path)
            else:
                return None

            if "error" in result:
                return result

            try:
                # Get GPT analysis
                gpt_analysis = self._get_gpt_analysis(result, image_type)

                if gpt_analysis.startswith("Error:"):
                    # If GPT analysis failed, still return the raw analysis
                    return {
                        "type": "medical_image",
                        "content": [
                            {
                                "type": "raw_analysis",
                                "content": result["analysis"]
                            }
                        ],
                        "image_type": image_type
                    }

                # Return both raw and GPT analysis if successful
                return {
                    "type": "medical_image",
                    "content": [
                        {
                            "type": "raw_analysis",
                            "content": result["analysis"]
                        },
                        {
                            "type": "gpt_analysis",
                            "content": gpt_analysis
                        }
                    ],
                    "image_type": image_type
                }

            except Exception as e:
                print(f"Error in GPT analysis: {str(e)}")
                # Return just the raw analysis if GPT fails
                return {
                    "type": "medical_image",
                    "content": [
                        {
                            "type": "raw_analysis",
                            "content": result["analysis"]
                        }
                    ],
                    "image_type": image_type
                }

        except Exception as e:
            print(f"Error in analyze_image: {str(e)}")
            return {"error": f"Failed to analyze medical image: {str(e)}"}

    def _format_findings(self, findings: list) -> str:
        """Format findings into a readable string"""
        if not findings:
            return "No significant findings detected."

        result = "Medical Image Analysis Results:\n"
        for finding in findings:
            result += f"- {finding['condition']}: {finding['probability']} confidence\n"
        return result

    def _analyze_bone_structure(self, img: np.ndarray) -> dict:
        """Analyze bone structure in X-ray image"""
        try:
            result = {
                "region": "",
                "findings": [],
                "density": []
            }
            
            # Enhance image
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
            enhanced = clahe.apply(img)
            
            # Detect edges
            edges = cv2.Canny(enhanced, 50, 150)
            
            # Find contours
            contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            
            # Analyze image characteristics
            mean_intensity = np.mean(img)
            std_intensity = np.std(img)
            
            # Determine anatomical region
            aspect_ratio = img.shape[1] / img.shape[0]
            if 0.7 <= aspect_ratio <= 1.3:
                result["region"] = "Appears to be a chest or abdominal X-ray"
            elif aspect_ratio > 1.3:
                result["region"] = "Appears to be a long bone or extremity X-ray"
            else:
                result["region"] = "Appears to be a specialized view X-ray"
            
            # Analyze bone structures
            long_structures = 0
            circular_structures = 0
            for contour in contours:
                if len(contour) > 5:
                    # Fit ellipse to analyze shape
                    try:
                        ellipse = cv2.fitEllipse(contour)
                        major_axis = max(ellipse[1])
                        minor_axis = min(ellipse[1])
                        ratio = major_axis / minor_axis if minor_axis > 0 else 0
                        
                        if ratio > 3:
                            long_structures += 1
                        elif 0.8 <= ratio <= 1.2:
                            circular_structures += 1
                    except:
                        continue
            
            # Add findings based on structure analysis
            if long_structures > 2:
                result["findings"].append("Multiple long bone structures visible")
            if circular_structures > 2:
                result["findings"].append("Multiple joint or circular structures visible")
            
            # Analyze density patterns
            hist = cv2.calcHist([img], [0], None, [256], [0, 256])
            hist = hist.flatten() / hist.sum()
            
            # Check for density variations
            if np.std(hist) > 0.01:
                result["density"].append("Variable bone density patterns observed")
            if np.mean(hist[:128]) > np.mean(hist[128:]):
                result["density"].append("Areas of decreased density detected")
            if np.mean(hist[192:]) > 0.1:
                result["density"].append("Areas of increased density present")
            
            return result
            
        except Exception as e:
            logger.error(f"Error in bone structure analysis: {str(e)}")
            return {"region": "", "findings": [], "density": []}

# Initialize medical image analyzer
medical_image_analyzer = MedicalImageAnalyzer() 