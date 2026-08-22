import os
import sys
import logging
from pydantic import BaseModel

# Add current directory and app directory to path
sys.path.append(os.path.abspath(os.path.dirname(__file__)))

from app.main import run_discovery_pipeline, StudentInputs
from app.telemetry import init_telemetry
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry import trace

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("verify_pipeline")

def test_pipeline_execution():
    logger.info("====================================================")
    logger.info("EDYSSEY PIPELINE INTEGRATION VERIFICATION")
    logger.info("====================================================")

    # 1. Set up an InMemorySpanExporter to verify trace spans
    init_telemetry()
    tracer_provider = trace.get_tracer_provider()
    memory_exporter = InMemorySpanExporter()
    span_processor = SimpleSpanProcessor(memory_exporter)
    tracer_provider.add_span_processor(span_processor)

    # 2. Setup inputs
    inputs = StudentInputs(
        student_name="Jane Doe",
        major="Computer Science",
        gpa=3.8,
        academic_level="Undergraduate",
        background_context="First-generation college student interested in artificial intelligence."
    )

    # 3. Execute pipeline
    import asyncio
    run_id = "test-run-12345"
    logger.info(f"Triggering pipeline synchronously for Student: {inputs.student_name}, Major: {inputs.major}")
    asyncio.run(run_discovery_pipeline(run_id, inputs))

    # 4. Extract finished spans
    spans = memory_exporter.get_finished_spans()
    
    logger.info("\n====================================================")
    logger.info("TELEMETRY VERIFICATION REPORT")
    logger.info("====================================================")
    logger.info(f"Total Spans Captured: {len(spans)}")

    # Print spans hierarchy
    span_names = [span.name for span in spans]
    logger.info(f"Spans emitted: {span_names}")

    # Check for root span edyssey_voyage
    root_span = next((s for s in spans if s.name == "edyssey_voyage"), None)
    if not root_span:
        logger.error("FAIL: Root span 'edyssey_voyage' not found!")
        sys.exit(1)
    logger.info("PASS: Root span 'edyssey_voyage' successfully emitted.")

    # Check for self-healing attributes on root span
    healing_triggered = root_span.attributes.get("healing.triggered")
    voyage_rerouted = root_span.attributes.get("voyage.rerouted")
    student_query = root_span.attributes.get("student.query")
    scholarship_title = root_span.attributes.get("match.scholarship_title")

    logger.info(f"Root Span Attributes:")
    logger.info(f"  - student.query: {student_query}")
    logger.info(f"  - healing.triggered: {healing_triggered}")
    logger.info(f"  - voyage.rerouted: {voyage_rerouted}")
    logger.info(f"  - match.scholarship_title: {scholarship_title}")

    logger.info("PASS: Root span verification completed.")

    # Check child spans
    tier1_span = next((s for s in spans if s.name == "tier1_direct_extraction"), None)
    tier2_span = next((s for s in spans if s.name == "tier2_serp_fallback"), None)
    llm_span = next((s for s in spans if s.name == "llm_match_and_draft"), None)
    port_span = next((s for s in spans if s.name == "port_upsert_entity"), None)

    if tier1_span:
        logger.info(f"PASS: Span 'tier1_direct_extraction' found. Status: {tier1_span.status.status_code}")
    else:
        logger.error("FAIL: Span 'tier1_direct_extraction' not found.")
        sys.exit(1)

    if healing_triggered:
        if tier2_span:
            logger.info(f"PASS: Span 'tier2_serp_fallback' found (Self-Healed). Status: {tier2_span.status.status_code}")
        else:
            logger.error("FAIL: Span 'tier2_serp_fallback' not found despite self-healing trigger.")
            sys.exit(1)
    else:
        logger.info("PASS: Standard extraction route completed successfully (no self-healing required).")

    if llm_span:
        logger.info(f"PASS: Span 'llm_match_and_draft' found. Status: {llm_span.status.status_code}")
    else:
        logger.error("FAIL: Span 'llm_match_and_draft' not found.")
        sys.exit(1)

    if port_span:
        logger.info(f"PASS: Span 'port_upsert_entity' found. Status: {port_span.status.status_code}")
    else:
        logger.error("FAIL: Span 'port_upsert_entity' not found.")
        sys.exit(1)

    logger.info("====================================================")
    logger.info("ALL INTEGRATION VERIFICATIONS PASSED SUCCESSFULLY!")
    logger.info("====================================================")

if __name__ == "__main__":
    test_pipeline_execution()
