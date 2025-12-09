import os
import logging
import json
from typing import Dict, Any, List
from openai import AzureOpenAI

logger = logging.getLogger(__name__)

class SemanticAnalyzer:
    """
    Wrapper for Azure OpenAI to perform semantic extraction on raw text.
    """
    def __init__(self, endpoint: str, key: str, deployment_name: str, api_version: str = "2023-12-01-preview"):
        self.deployment_name = deployment_name
        
        try:
            self.client = AzureOpenAI(
                azure_endpoint=endpoint,
                api_key=key,
                api_version=api_version
            )
        except Exception as e:
            logger.error(f"Failed to initialize Azure OpenAI client: {e}")
            raise

    def extract_structure(self, raw_text: str) -> Dict[str, Any]:
        """
        Sends text to GPT to extract specific semantic sections.
        
        Args:
            raw_text: The unstructured text from the document.
        """
        logger.info(f"Sending text ({len(raw_text)} chars) to Azure OpenAI for semantic extraction...")

        # 1. Define the System Persona
        # We enforce JSON output for machine readability.
        system_message = f"""
        You are an expert analyst specializing in analysis.
        Your goal is to extract key information from the user's provided text.
        
        Output MUST be a valid JSON object with the following structure:
        {{
            "summary": "A concise executive summary (3-5 sentences).",
            "key_entities": ["List", "of", "company", "names", "or", "dates"],
            "requirements": [
                {{ "id": "REQ-1", "text": "The requirement text", "category": "Technical/Legal/Pricing" }}
            ],
            "questions_to_answer": [
                "List of explicit questions the document asks us to answer."
            ]
        }}
        """

        # 2. Handle Token Limits (Simple Truncation)
        # In a production system, you would use a tokenizer to count tokens exactly.
        # GPT-4o supports 128k context, but let's be safe.
        max_chars = 100000 
        safe_text = raw_text[:max_chars]

        try:
            response = self.client.chat.completions.create(
                model=self.deployment_name,
                messages=[
                    {"role": "system", "content": system_message},
                    {"role": "user", "content": f"Analyze this document:\n\n{safe_text}"}
                ],
                temperature=0.3, # Low temperature for factual extraction
                response_format={"type": "json_object"} # Force JSON mode
            )
            
            # 3. Parse and Return
            content = response.choices[0].message.content
            return json.loads(content)

        except json.JSONDecodeError:
            logger.error("Model did not return valid JSON.")
            return {"error": "Invalid JSON output from AI", "raw_output": content}
        except Exception as e:
            logger.error(f"Azure OpenAI Call Failed: {e}")
            return {"error": str(e)}