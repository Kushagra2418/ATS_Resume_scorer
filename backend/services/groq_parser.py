import os
import json 
import logging
from typing import Dict

from groq import Groq

logger=logging.getLogger('ats_resume_scorer')


GROQ_MODEL='qwen/qwen3.8-27b'
GROQ_MAX_OUTPUT_TOKENS = 900

_RESUME_EXPERIENCE_SCHEMA = {
    "type": "object",
    "properties": {
        "job_title": {"type": "string"},
        "company": {"type": "string"},
        "start_date": {"type": "string"},
        "end_date": {"type": "string"},
        "duration_months": {"type": "integer"},
        "description": {"type": "string"},
    },
    "required": [
        "job_title", "company", "start_date", "end_date",
        "duration_months", "description",
    ],
    "additionalProperties": False,
}

_RESUME_EDUCATION_SCHEMA = {
    "type": "object",
    "properties": {
        "degree": {"type": "string"},
        "institution": {"type": "string"},
        "year": {"type": "string"},
    },
    "required": ["degree", "institution", "year"],
    "additionalProperties": False,
}

_RESUME_PROJECT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "description": {"type": "string"},
        "technologies": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "description", "technologies"],
    "additionalProperties": False,
}

RESUME_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "resume_analysis",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "email": {"type": "string"},
                "phone": {"type": "string"},
                "linkedin": {"type": "string"},
                "github": {"type": "string"},
                "professional_summary": {"type": "string"},
                "skills": {"type": "array", "items": {"type": "string"}},
                "experience": {
                    "type": "array",
                    "items": _RESUME_EXPERIENCE_SCHEMA,
                },
                "education": {
                    "type": "array",
                    "items": _RESUME_EDUCATION_SCHEMA,
                },
                "certifications": {"type": "array", "items": {"type": "string"}},
                "projects": {
                    "type": "array",
                    "items": _RESUME_PROJECT_SCHEMA,
                },
                "action_verbs": {"type": "array", "items": {"type": "string"}},
                "keywords": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "name", "email", "phone", "linkedin", "github",
                "professional_summary", "skills", "experience", "education",
                "certifications", "projects", "action_verbs", "keywords",
            ],
            "additionalProperties": False,
        },
    },
}

JOB_DESCRIPTION_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "job_description_analysis",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "job_title": {"type": "string"},
                "required_skills": {"type": "array", "items": {"type": "string"}},
                "preferred_skills": {"type": "array", "items": {"type": "string"}},
                "experience_required": {"type": "string"},
                "education_required": {"type": "string"},
                "key_responsibilities": {"type": "array", "items": {"type": "string"}},
                "keywords": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "job_title", "required_skills", "preferred_skills",
                "experience_required", "education_required",
                "key_responsibilities", "keywords",
            ],
            "additionalProperties": False,
        },
    },
}

_client=None

def _get_client()->Groq:
    global _client
    if _client is None:
        api_key=os.getenv('GROQ_API_KEY')

        if not api_key:
            raise ValueError("GROQ_API_KEY environment variable not set")
        _client=Groq(api_key=api_key)
    return _client

RESUME_SYSTEM_PROMPT = (
    "You are a resume parser. Extract information from the resume "
    "and return ONLY a valid JSON object. No explanation, no markdown."
)

RESUME_USER_PROMPT = """Extract the following from this resume and return as JSON:
{{
  "name": "full name",
  "email": "email address",
  "phone": "phone number",
  "linkedin": "LinkedIn URL if present, otherwise null",
  "github": "GitHub URL if present, otherwise null",
  "professional_summary": "the full text of the Summary, Profile, About Me, Objective, or Professional Summary section at the top of the resume. Copy the ENTIRE paragraph exactly as written. If no such section exists, return an empty string.",
  "skills": ["list", "of", "skills"],
  "experience": [
    {{
      "job_title": "",
      "company": "",
      "start_date": "",
      "end_date": "",
      "duration_months": 0,
      "description": ""
    }}
  ],
  "education": [
    {{
      "degree": "",
      "institution": "",
      "year": ""
    }}
  ],
  "certifications": ["list of certifications"],
  "projects": [
    {{
      "title": "project name",
      "description": "what the project does and how it was built",
      "technologies": ["tech", "used"]
    }}
  ],
  "action_verbs": ["strong action verbs used in bullet points, e.g. developed, implemented, designed"],
  "keywords": ["important keywords and phrases from the resume for ATS matching"]
}}

Important instructions:
- For duration_months, calculate the number of months between start_date and end_date. If end_date is "Present" or "Current", calculate from start_date to now.
- Keep the summary to at most 120 characters.
- Return at most 20 skills, the three most recent experience entries, two education entries,
  10 certifications, three projects, 10 action verbs, and 20 keywords.
- Keep each experience and project description to at most 100 characters.
- For skills, extract the most relevant technical and soft skills mentioned in the resume.
- For action_verbs, find verbs that start bullet points or describe achievements.
- For keywords, extract the most relevant noun phrases and technical terms for ATS matching.
- Return ONLY valid JSON. No markdown code fences, no explanation.

Resume Text:
{raw_text}"""

def _call_groq(
    client: Groq,
    system_prompt: str,
    user_prompt: str,
    response_format: Dict,
) -> str:
    response = client.chat.completions.create(
        model=GROQ_MODEL, 
        messages=[
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt}
        ],
        temperature=0.0,
        max_tokens=GROQ_MAX_OUTPUT_TOKENS,
        response_format=response_format,
    )

    return response.choices[0].message.content.strip()

def _try_parse_json(text: str) -> dict | None:

    # Strip markdown code fences if present
    cleaned = text.strip()
    if cleaned.startswith("```"):

        # Remove opening fence (```json or ```)
        first_newline = cleaned.index("\n") if "\n" in cleaned else len(cleaned)
        cleaned = cleaned[first_newline + 1:]
        # Remove closing fence
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        cleaned = cleaned[start:end + 1]

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return None
    
def parse_resume(raw_text: str)->Dict:

    client=_get_client()
    prompt=RESUME_USER_PROMPT.format(raw_text=raw_text)
    raw_response = _call_groq(
        client, RESUME_SYSTEM_PROMPT, prompt, RESUME_RESPONSE_FORMAT
    )
    result=_try_parse_json(raw_response)

    if result is not None:
        return _validate_resume_result(result)
    

    logger.warning("Groq resume parse: first attempt returned invalid JSON, retrying with a compact response.")
    strict_prompt = (
        "Return one valid JSON object only, with no markdown. Keep the output short: "
        "summary <=120 characters; at most 15 skills, 2 experience entries, 2 education "
        "entries, 2 projects, 8 action verbs, and 15 keywords; descriptions <=80 characters. "
        "Include all requested keys and use empty values when missing.\n\n"
        + prompt
    )
    raw_response = _call_groq(
        client, RESUME_SYSTEM_PROMPT, strict_prompt, RESUME_RESPONSE_FORMAT
    )
    result = _try_parse_json(raw_response)
    if result is not None:
        return _validate_resume_result(result)

    logger.error("Groq resume parse failed after retry (response length: %d characters).", len(raw_response))
    raise ValueError("Groq returned invalid resume data after retry. Please retry the analysis.")
    
JD_SYSTEM_PROMPT = (
    "You are a job description parser. Extract information and "
    "return ONLY a valid JSON object. No explanation, no markdown."
)

JD_USER_PROMPT = """Extract the following from this job description and return as JSON:
{{
  "job_title": "",
  "required_skills": ["list of must-have skills"],
  "preferred_skills": ["list of nice-to-have skills"],
  "experience_required": "",
  "education_required": "",
  "key_responsibilities": ["list of responsibilities"],
  "keywords": ["important keywords and phrases for ATS matching"]
}}

Important instructions:
- required_skills: skills explicitly stated as required or must-have.
- preferred_skills: skills stated as preferred, nice-to-have, or bonus.
- Limit each skills list to 25 items and keywords to 30 items.
- Keep responsibilities concise and limit them to 10 items.
- keywords: extract the most important terms an ATS system would match against,
  including skills, technologies, certifications, and domain terms.
- Return ONLY valid JSON. No markdown code fences, no explanation.

Job Description Text:
{raw_text}"""

def parse_job_description(raw_text: str) -> Dict:
    client = _get_client()
    prompt = JD_USER_PROMPT.format(raw_text=raw_text)

    raw_response = _call_groq(
        client, JD_SYSTEM_PROMPT, prompt, JOB_DESCRIPTION_RESPONSE_FORMAT
    )
    result = _try_parse_json(raw_response)
    if result is not None:
        return _validate_jd_result(result)

    logger.warning("Groq JD parse: first attempt returned invalid JSON, retrying...")
    strict_prompt = (
        "Your previous response was not valid JSON. "
        "Return ONLY the raw JSON object, no markdown, no explanation, no code fences.\n\n"
        + prompt
    )
    raw_response = _call_groq(
        client, JD_SYSTEM_PROMPT, strict_prompt, JOB_DESCRIPTION_RESPONSE_FORMAT
    )
    result = _try_parse_json(raw_response)
    if result is not None:
        return _validate_jd_result(result)

    logger.error("Groq job-description parse failed after retry (response length: %d characters).", len(raw_response))
    raise ValueError("Groq returned invalid job-description data after retry. Please retry the analysis.")

#it will make sure, that the parse json has all the valid fields we expect
def _validate_jd_result(result: dict) -> dict:
    
    defaults = {
        "job_title": "",
        "required_skills": [],
        "preferred_skills": [],
        "experience_required": "",
        "education_required": "",
        "key_responsibilities": [],
        "keywords": [],
    }

    for key, default in defaults.items():
        if key not in result or result[key] is None:
            result[key] = default
        if isinstance(default, list) and not isinstance(result[key], list):
            result[key] = default

    return result


#to make sure the parse json has all the valid json fields
def _validate_resume_result(result: dict) -> dict:

    defaults = {
        "name": "",
        "email": None,
        "phone": None,
        "linkedin": None,
        "github": None,
        "professional_summary": "",
        "skills": [],
        "experience": [],
        "education": [],
        "certifications": [],
        "projects": [],
        "action_verbs": [],
        "keywords": [],
    }
    for key, default in defaults.items():
        if key not in result or result[key] is None:
            result[key] = default
            
        # Ensure list fields are actually lists
        if isinstance(default, list) and not isinstance(result[key], list):
            result[key] = default

    #Validate experience entries
    for exp in result.get("experience", []):
        if not isinstance(exp, dict):
            continue
        exp.setdefault("job_title", "")
        exp.setdefault("company", "")
        exp.setdefault("start_date", "")
        exp.setdefault("end_date", "")
        exp.setdefault("duration_months", 0)
        exp.setdefault("description", "")
        #Ensure duration_months is an int
        try:
            exp["duration_months"] = int(exp["duration_months"])
        except (ValueError, TypeError):
            exp["duration_months"] = 0

    #Validate project entries
    for proj in result.get("projects", []):
        if not isinstance(proj, dict):
            continue
        proj.setdefault("title", "")
        proj.setdefault("description", "")
        proj.setdefault("technologies", [])

    return result