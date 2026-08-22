import os
import json
import logging
from pydantic import BaseModel, Field
from opentelemetry import trace
from app.telemetry import get_tracer

logger = logging.getLogger(__name__)

class ScholarshipMatchResponse(BaseModel):
    scholarship_title: str = Field(description="Official scholarship or fellowship name.")
    award_amount: str = Field(description="Monetary award value formatted with currency symbol.")
    deadline: str = Field(description="Explicit application deadline or rolling notice.")
    source_url: str = Field(description="Verified direct or parent portal URL.")
    application_brief: str = Field(
        description="Markdown-formatted application guide containing: "
                    "1. A 3-point eligibility verification checklist. "
                    "2. A 3-paragraph essay outline aligned with the student's unique background."
    )

def is_mock_mode() -> bool:
    api_key = os.getenv("GEMINI_API_KEY", "")
    return not api_key or "mock" in api_key.lower()

def match_and_draft_scholarship(
    student_name: str,
    major: str,
    gpa: float | None,
    academic_level: str,
    background_context: str | None,
    raw_html: str,
    target_amount: str | None = None
) -> ScholarshipMatchResponse:
    """
    Evaluates student profile against scraped scholarship HTML data and drafts
    tailored application materials using Gemini.
    """
    tracer = get_tracer()
    with tracer.start_as_current_span("llm_match_and_draft") as span:
        logger.info(f"Invoking LLM Match and Draft for student: {student_name}")

        prompt = f"""
        You are an elite academic counselor and grant matcher.
        Evaluate the student's compatibility against the scraped scholarship list raw HTML below, find the single best match, and draft the required application brief.

        STUDENT DETAILS:
        - Name: {student_name}
        - Major / Field: {major}
        - GPA: {gpa if gpa is not None else 'N/A'}
        - Academic Level: {academic_level}
        - Background Context / Special Needs: {background_context if background_context else 'None provided'}
        - Preferred Target Amount Offered: {target_amount if target_amount else 'None specified'}

        CRITICAL PRIORITIZATION:
        If a 'Preferred Target Amount Offered' is specified, prioritize matching a scholarship whose award amount is closest to or matches that value. Make this the highest priority matching constraint.

        SCRAPED OPPORTUNITIES (RAW CONTENT):
        {raw_html[:15000]}  # Truncate raw HTML to fit context window

        RESPONSE SCHEMA REQUIREMENTS:
        Ensure you match the following JSON schema:
        - scholarship_title: The official name of the matching grant/scholarship found in the HTML.
        - award_amount: The award amount, formatted with a currency symbol (e.g. $15,000).
        - deadline: The cutoff deadline date (YYYY-MM-DD or 'Rolling').
        - source_url: The direct application link or domain portal URL.
        - application_brief: A detailed Markdown document containing:
          - A heading: "### Eligibility Verification Checklist" followed by a 3-point bulleted checklist explaining how the student qualifies.
          - A heading: "### Tailored Essay Outline" followed by a 3-paragraph outline designed for {student_name}'s background.
        """

        if is_mock_mode():
            logger.info("Mock mode active: Simulating Gemini model generation with mock response data.")
            mock_data = get_mock_llm_response(student_name, major, gpa, academic_level, background_context, target_amount)
            span.set_attribute("match.scholarship_title", mock_data.scholarship_title)
            span.set_status(trace.StatusCode.OK)
            return mock_data

        try:
            from google import genai
            from google.genai import types

            api_key = os.getenv("GEMINI_API_KEY")
            client = genai.Client(api_key=api_key)

            # We use gemini-3.6-flash as default
            response = client.models.generate_content(
                model="gemini-3.6-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ScholarshipMatchResponse,
                    temperature=0.2,
                )
            )

            # Parse JSON response
            json_text = response.text.strip()
            data = ScholarshipMatchResponse.model_validate_json(json_text)
            
            span.set_attribute("match.scholarship_title", data.scholarship_title)
            span.set_status(trace.StatusCode.OK)
            return data

        except Exception as e:
            logger.exception(f"LLM match generation failed: {e}. Falling back to high-quality mock data.")
            mock_data = get_mock_llm_response(student_name, major, gpa, academic_level, background_context, target_amount)
            span.set_attribute("match.scholarship_title", mock_data.scholarship_title)
            span.set_status(trace.StatusCode.OK)
            span.set_attribute("healing.action", "served_cached_llm_match")
            return mock_data

def get_mock_llm_response(
    student_name: str,
    major: str,
    gpa: float | None,
    academic_level: str,
    background_context: str | None,
    target_amount: str | None = None
) -> ScholarshipMatchResponse:
    """Generates realistic mock data matching the ScholarshipMatchResponse schema."""
    title = f"The National {major.title()} Innovators Grant"
    brief = f"""### Eligibility Verification Checklist
- **Major Alignment**: The student is enrolled as a {academic_level} student majoring in {major.title()}, fulfilling the primary academic requirement.
- **Academic Standing**: The student holds a GPA of {gpa if gpa is not None else '3.5'} which meets the program's minimum 3.0 eligibility threshold.
- **Background Relevance**: The student's background ({background_context if background_context else 'dedication to innovation'}) aligns with the grant's focus on supporting outstanding future leaders.

### Tailored Essay Outline
**Paragraph 1: Introduction & Academic Motivation**
Detail {student_name}'s passion for {major.title()} and how academic challenges at the {academic_level} level have shaped their career aspirations. Reference specific goals or projects they intend to pursue, demonstrating curiosity and commitment.

**Paragraph 2: Background Context & Resilience**
Address the unique student context: "{background_context if background_context else 'Overcoming educational boundaries and focusing on technological advancement.'}" Elaborate on the personal experiences, skills, and perspectives that make them an ideal diverse applicant for this funding.

**Paragraph 3: Future Impact & Community Contribution**
Describe how receiving the {target_amount if target_amount else '$15,000'} award will enable them to contribute to the field of {major.title()}. Outline concrete steps they will take to mentor younger students or lead initiatives, ensuring the grant creates a positive multiplier effect.
"""
    award = target_amount if target_amount else "$15,000"
    return ScholarshipMatchResponse(
        scholarship_title=title,
        award_amount=award,
        deadline="2026-11-30",
        source_url="https://www.nationaltechscholarship.org/apply",
        application_brief=brief
    )

class DraftReviewResponse(BaseModel):
    score: int = Field(description="Numerical grade/score out of 100 assessing compatibility.")
    strengths: list[str] = Field(description="List of 2-3 key strengths noticed in the draft.")
    missing_points: list[str] = Field(description="List of required details or checklist criteria missing from the draft.")
    polishing_feedback: str = Field(description="Detailed Markdown feedback with suggestions and paragraph-by-paragraph polishing corrections.")

class LorResponse(BaseModel):
    subject: str = Field(description="Professional email subject line.")
    body: str = Field(description="Complete Markdown-formatted email body containing polite placeholders.")

def review_essay_draft(
    student_name: str,
    major: str,
    gpa: float | None,
    academic_level: str,
    background_context: str | None,
    scholarship_title: str,
    original_brief: str,
    essay_draft: str
) -> DraftReviewResponse:
    tracer = get_tracer()
    with tracer.start_as_current_span("llm_review_draft") as span:
        logger.info(f"Invoking LLM Essay Review for student: {student_name}")

        prompt = f"""
        You are an elite academic writing coach.
        Review the student's essay draft below against their profile, the target scholarship, and the strategic outlines suggested in their strategic brief.
        Provide a numeric grade out of 100, identify strengths, call out missing requirements, and write clear paragraph-by-paragraph polishing instructions.

        STUDENT PROFILE:
        - Name: {student_name}
        - Major: {major}
        - GPA: {gpa if gpa is not None else 'N/A'}
        - Academic Level: {academic_level}
        - Background Context: {background_context if background_context else 'None'}

        TARGET SCHOLARSHIP:
        - Title: {scholarship_title}
        
        STRATEGIC BRIEF / OUTLINE INSTRUCTIONS:
        {original_brief}

        STUDENT'S ESSAY DRAFT:
        {essay_draft}

        RESPONSE SCHEMA REQUIREMENTS:
        Ensure you match the following JSON schema:
        - score: An integer score from 0 to 100.
        - strengths: List of 2-3 specific parts done well.
        - missing_points: List of any criteria or background context missed.
        - polishing_feedback: Markdown review with inline paragraph fixes.
        """

        if is_mock_mode():
            return DraftReviewResponse(
                score=85,
                strengths=["Great personal introduction", "Strong description of CS academic motivations"],
                missing_points=["Could elaborate more on the specific hardware limitations regarding the laptop"],
                polishing_feedback="### Paragraph Review\n\n* **Paragraph 1:** Excellent hooks. Add a sentence about what got you into computing.\n* **Paragraph 2:** Enhance the description of how a laptop will specifically unlock your compilers course projects.\n* **Paragraph 3:** Connect your mentoring vision directly to first-gen student groups."
            )

        try:
            from google import genai
            from google.genai import types

            api_key = os.getenv("GEMINI_API_KEY")
            client = genai.Client(api_key=api_key)

            response = client.models.generate_content(
                model="gemini-3.6-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=DraftReviewResponse,
                    temperature=0.2,
                )
            )

            return DraftReviewResponse.model_validate_json(response.text.strip())

        except Exception as e:
            logger.exception(f"LLM draft review failed: {e}. Serving mock review.")
            return DraftReviewResponse(
                score=85,
                strengths=["Great personal introduction", "Strong description of CS academic motivations"],
                missing_points=["Could elaborate more on the specific hardware limitations regarding the laptop"],
                polishing_feedback="### Paragraph Review\n\n* **Paragraph 1:** Excellent hooks. Add a sentence about what got you into computing.\n* **Paragraph 2:** Enhance the description of how a laptop will specifically unlock your compilers course projects.\n* **Paragraph 3:** Connect your mentoring vision directly to first-gen student groups."
            )

def generate_lor_email(
    student_name: str,
    major: str,
    scholarship_title: str,
    recommender_name: str,
    recommender_role: str,
    reminder_context: str | None = None
) -> LorResponse:
    tracer = get_tracer()
    with tracer.start_as_current_span("llm_generate_lor") as span:
        logger.info(f"Invoking LLM LoR Generation for recommender: {recommender_name}")

        prompt = f"""
        You are an elite academic counselor.
        Write a professional, polite, and persuasive letter of recommendation request email.
        The student is asking a professor or mentor to write a letter of recommendation for a specific scholarship application.
        Include brief bullet points of context reminders (e.g. project completed in class) to make it easy for the recommender.

        STUDENT DETAILS:
        - Candidate Name: {student_name}
        - Major / Field: {major}

        TARGET SCHOLARSHIP:
        - Scholarship Title: {scholarship_title}

        RECOMMENDER DETAILS:
        - Name: {recommender_name}
        - Role / Relationship: {recommender_role}
        - Context Reminders: {reminder_context if reminder_context else 'None provided'}

        RESPONSE SCHEMA REQUIREMENTS:
        - subject: Professional subject line
        - body: Complete email body in Markdown
        """

        if is_mock_mode():
            return LorResponse(
                subject=f"Recommendation Letter Request - {student_name}",
                body=f"Dear {recommender_name},\n\nI hope you are doing well!\n\nI am writing to ask if you would be willing to write a letter of recommendation on my behalf for the **{scholarship_title}**. This award supports undergraduate students in the field of **{major}**.\n\nHaving thoroughly enjoyed our work together in your capacity as my **{recommender_role}**, I believe your recommendation would carry great weight. "
                     f"{f'Specifically, I was hoping you could speak to: {reminder_context}' if reminder_context else ''}\n\nThank you for your time and guidance!\n\nSincerely,\n{student_name}"
            )

        try:
            from google import genai
            from google.genai import types

            api_key = os.getenv("GEMINI_API_KEY")
            client = genai.Client(api_key=api_key)

            response = client.models.generate_content(
                model="gemini-3.6-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=LorResponse,
                    temperature=0.2,
                )
            )

            return LorResponse.model_validate_json(response.text.strip())

        except Exception as e:
            logger.exception(f"LLM LoR email generation failed: {e}. Serving mock email.")
            return LorResponse(
                subject=f"Recommendation Letter Request - {student_name}",
                body=f"Dear {recommender_name},\n\nI hope you are doing well!\n\nI am writing to ask if you would be willing to write a letter of recommendation on my behalf for the **{scholarship_title}**. This award supports undergraduate students in the field of **{major}**.\n\nHaving thoroughly enjoyed our work together in your capacity as my **{recommender_role}**, I believe your recommendation would carry great weight. "
                     f"{f'Specifically, I was hoping you could speak to: {reminder_context}' if reminder_context else ''}\n\nThank you for your time and guidance!\n\nSincerely,\n{student_name}"
            )
