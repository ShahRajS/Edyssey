import os
import logging
import time
from contextlib import asynccontextmanager
from fastapi import FastAPI, BackgroundTasks, status, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from dotenv import load_dotenv

# Load environment variables first
load_dotenv()

from app.telemetry import init_telemetry, get_tracer
from app.scraper import tier1_scrape, tier2_scrape, ScraperError
from app.llm_matcher import match_and_draft_scholarship, review_essay_draft, generate_lor_email
from app.port_client import upsert_scholarship_entity

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(name)s - %(message)s")
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize OpenTelemetry configuration
    init_telemetry()
    logger.info("Edyssey Engine successfully started and telemetry initialized.")
    yield

# Initialize FastAPI application
app = FastAPI(title="Edyssey Scholarship Discovery Engine", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")

# Schema for incoming Port Action payload
class StudentInputs(BaseModel):
    student_name: str
    major: str
    gpa: float | None = None
    academic_level: str
    background_context: str | None = None
    target_amount: str | None = None

class PortWebhookPayload(BaseModel):
    runId: str
    inputs: StudentInputs

@app.get("/")
def read_root():
    template_path = os.path.join(os.path.dirname(__file__), "templates", "index.html")
    if os.path.exists(template_path):
        with open(template_path, "r") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>Edyssey Frontend Template Not Found</h1>")

@app.post("/api/match")
async def api_match_scholarship(inputs: StudentInputs):
    start_time = time.time()
    tracer = get_tracer()
    
    with tracer.start_as_current_span("edyssey_voyage") as root_span:
        root_span.set_attribute("student.name", inputs.student_name)
        root_span.set_attribute("student.major", inputs.major)
        root_span.set_attribute("student.academic_level", inputs.academic_level)
        
        search_query = f"{inputs.major} scholarships"
        root_span.set_attribute("student.query", search_query)
        root_span.set_attribute("healing.triggered", False)
        root_span.set_attribute("voyage.rerouted", False)
        
        raw_html = ""
        extraction_tier = "FairWinds - Standard"
        healing_triggered = False
        
        # Get span context to retrieve trace_id
        span_context = root_span.get_span_context()
        trace_id = format(span_context.trace_id, "032x")
        
        # Step 1: Tier 1 Scrape
        try:
            raw_html = await tier1_scrape(inputs.major, inputs.academic_level)
        except Exception as e:
            logger.warning(f"Tier 1 Extraction failed: {e}. Initiating Self-Healing...")
            root_span.set_attribute("healing.triggered", True)
            root_span.set_attribute("voyage.rerouted", True)
            root_span.set_attribute("healing.action", "escalated_to_tier2")
            root_span.add_event("self_healing_escalation", {"reason": str(e)})
            
            healing_triggered = True
            extraction_tier = "Rerouted - Self-Healed"
            
            # Step 2: Tier 2 Scrape (Self-Healed Fallback)
            try:
                raw_html = await tier2_scrape(inputs.major, inputs.academic_level)
            except Exception as t2_err:
                root_span.record_exception(t2_err)
                raise HTTPException(status_code=502, detail=f"Scraping failed: {str(t2_err)}")
                
        # Step 3: LLM Match and Outline Generation
        try:
            match_result = match_and_draft_scholarship(
                student_name=inputs.student_name,
                major=inputs.major,
                gpa=inputs.gpa,
                academic_level=inputs.academic_level,
                background_context=inputs.background_context,
                raw_html=raw_html,
                target_amount=inputs.target_amount
            )
            root_span.set_attribute("match.scholarship_title", match_result.scholarship_title)
        except Exception as llm_err:
            root_span.record_exception(llm_err)
            raise HTTPException(status_code=502, detail=f"LLM match generation failed: {str(llm_err)}")
            
        # Step 4: Upsert to Port Catalog
        try:
            upsert_scholarship_entity(
                student_name=inputs.student_name,
                scholarship_title=match_result.scholarship_title,
                award_amount=match_result.award_amount,
                deadline=match_result.deadline,
                source_url=match_result.source_url,
                extraction_tier=extraction_tier,
                application_brief=match_result.application_brief,
                status="Discovered"
            )
        except Exception as port_err:
            logger.error(f"Port upsert failed: {port_err}")
            root_span.record_exception(port_err)
            
        latency = round(time.time() - start_time, 2)
        
        return {
            "scholarship_title": match_result.scholarship_title,
            "award_amount": match_result.award_amount,
            "deadline": match_result.deadline,
            "source_url": match_result.source_url,
            "application_brief": match_result.application_brief,
            "latency": latency,
            "healing_triggered": healing_triggered,
            "extraction_tier": extraction_tier,
            "trace_id": trace_id,
            "trace_url": f"http://localhost:8080/trace/{trace_id}"
        }

@app.get("/health")
def health_check():
    return {"status": "healthy", "service": "edyssey-engine"}

async def run_discovery_pipeline(run_id: str, inputs: StudentInputs):
    """
    Executes the scholarship discovery, LLM matching, and Port catalog upsert
    orchestrated inside the OpenTelemetry spans.
    """
    tracer = get_tracer()
    
    # Start root span
    with tracer.start_as_current_span("edyssey_voyage") as root_span:
        logger.info(f"Starting discovery pipeline run: {run_id}")
        
        # Configure initial span attributes
        root_span.set_attribute("student.name", inputs.student_name)
        root_span.set_attribute("student.major", inputs.major)
        root_span.set_attribute("student.academic_level", inputs.academic_level)
        
        search_query = f"{inputs.major} scholarships"
        root_span.set_attribute("student.query", search_query)
        
        # Initialize healing/rerouting flags to default False
        root_span.set_attribute("healing.triggered", False)
        root_span.set_attribute("voyage.rerouted", False)
        
        raw_html = ""
        extraction_tier = "FairWinds - Standard"
        
        # Step 1: Tier 1 Scrape Attempt
        try:
            raw_html = await tier1_scrape(inputs.major, inputs.academic_level)
            logger.info("Tier 1 Extraction successful.")
        except Exception as e:
            logger.warning(f"Tier 1 Extraction failed: {e}. Initiating Autonomous Self-Healing...")
            
            # Record healing trigger events on root span
            root_span.set_attribute("healing.triggered", True)
            root_span.set_attribute("voyage.rerouted", True)
            root_span.set_attribute("healing.action", "escalated_to_tier2")
            root_span.add_event("self_healing_escalation", {"reason": str(e)})
            
            extraction_tier = "Rerouted - Self-Healed"
            
            # Step 2: Tier 2 Fallback Attempt
            try:
                raw_html = await tier2_scrape(inputs.major, inputs.academic_level)
                logger.info("Tier 2 Fallback Extraction successful.")
            except Exception as t2_err:
                logger.error(f"Tier 2 Fallback failed: {t2_err}. Aborting pipeline.")
                root_span.record_exception(t2_err)
                return
                
        # Step 3: LLM Match and Outline Draft
        try:
            match_result = match_and_draft_scholarship(
                student_name=inputs.student_name,
                major=inputs.major,
                gpa=inputs.gpa,
                academic_level=inputs.academic_level,
                background_context=inputs.background_context,
                raw_html=raw_html,
                target_amount=inputs.target_amount
            )
            logger.info(f"LLM successfully matched scholarship: '{match_result.scholarship_title}'")
            root_span.set_attribute("match.scholarship_title", match_result.scholarship_title)
        except Exception as llm_err:
            logger.error(f"LLM processing failed: {llm_err}")
            root_span.record_exception(llm_err)
            return

        # Step 4: Upsert Match Entity to Port
        try:
            success = upsert_scholarship_entity(
                student_name=inputs.student_name,
                scholarship_title=match_result.scholarship_title,
                award_amount=match_result.award_amount,
                deadline=match_result.deadline,
                source_url=match_result.source_url,
                extraction_tier=extraction_tier,
                application_brief=match_result.application_brief,
                status="Discovered"
            )
            if success:
                logger.info(f"Port entity catalog update succeeded.")
            else:
                logger.error("Port entity catalog update failed.")
        except Exception as port_err:
            logger.error(f"Port catalog update raised an exception: {port_err}")
            root_span.record_exception(port_err)

@app.post("/webhook", status_code=status.HTTP_202_ACCEPTED)
def port_action_intake(payload: PortWebhookPayload, background_tasks: BackgroundTasks):
    """
    Accepts self-service action triggers from Port.
    Validates inputs and immediately executes the discovery pipeline in a background task.
    """
    logger.info(f"Received webhook callback from Port for Action Run: {payload.runId}")
    
    # Trigger non-blocking pipeline execution in the background
    background_tasks.add_task(run_discovery_pipeline, payload.runId, payload.inputs)
    
    # Immediately return status 202 Accepted
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "status": "accepted",
            "message": "Scholarship discovery and application generation pipeline triggered asynchronously.",
            "runId": payload.runId
        }
    )

class DraftReviewRequest(BaseModel):
    student_profile: StudentInputs
    scholarship_title: str
    original_brief: str
    essay_draft: str

class LorRequest(BaseModel):
    student_name: str
    major: str
    scholarship_title: str
    recommender_name: str
    recommender_role: str
    reminder_context: str | None = None

@app.post("/api/review-draft")
def api_review_draft(payload: DraftReviewRequest):
    """
    Evaluates an essay draft using Gemini and returns structured feedback.
    """
    try:
        feedback = review_essay_draft(
            student_name=payload.student_profile.student_name,
            major=payload.student_profile.major,
            gpa=payload.student_profile.gpa,
            academic_level=payload.student_profile.academic_level,
            background_context=payload.student_profile.background_context,
            scholarship_title=payload.scholarship_title,
            original_brief=payload.original_brief,
            essay_draft=payload.essay_draft
        )
        return feedback
    except Exception as e:
        logger.exception(f"Draft review API endpoint failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/generate-lor")
def api_generate_lor(payload: LorRequest):
    """
    Generates a professional LoR email solicitor template.
    """
    try:
        email_data = generate_lor_email(
            student_name=payload.student_name,
            major=payload.major,
            scholarship_title=payload.scholarship_title,
            recommender_name=payload.recommender_name,
            recommender_role=payload.recommender_role,
            reminder_context=payload.reminder_context
        )
        return email_data
    except Exception as e:
        logger.exception(f"LoR request generation API endpoint failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
