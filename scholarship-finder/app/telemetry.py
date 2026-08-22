import os
import logging
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.sdk.resources import Resource

logger = logging.getLogger(__name__)

# Cache the tracer instance
_tracer = None

def init_telemetry():
    global _tracer
    if _tracer is not None:
        return _tracer

    # Service Resource
    service_name = os.getenv("OTEL_SERVICE_NAME", "edyssey-engine")
    resource = Resource.create(attributes={
        "service.name": service_name,
        "service.version": "1.0.0"
    })

    provider = TracerProvider(resource=resource)
    trace.set_tracer_provider(provider)

    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317")
    protocol = os.getenv("OTEL_EXPORTER_OTLP_PROTOCOL", "grpc").lower()

    span_processor = None

    try:
        if "http" in protocol:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            # If the user did not set a specific protocol path (e.g. /v1/traces), HTTP exporter will append it automatically.
            # But SigNoz Cloud/Local endpoint handles it. Let's pass the endpoint.
            exporter = OTLPSpanExporter(endpoint=endpoint)
            logger.info(f"Initialized OpenTelemetry OTLP/HTTP trace exporter. Endpoint: {endpoint}")
        else:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
            # Remove http:// or https:// from endpoint for gRPC if present, since gRPC endpoint is host:port
            grpc_endpoint = endpoint
            if "://" in endpoint:
                grpc_endpoint = endpoint.split("://")[1]
            
            insecure = not endpoint.startswith("https://")
            exporter = OTLPSpanExporter(endpoint=grpc_endpoint, insecure=insecure)
            logger.info(f"Initialized OpenTelemetry OTLP/gRPC trace exporter. Endpoint: {grpc_endpoint} (insecure={insecure})")

        span_processor = BatchSpanProcessor(exporter)
        provider.add_span_processor(span_processor)
    except Exception as e:
        logger.warning(f"Failed to initialize OTLP Span Exporter: {e}. Falling back to ConsoleSpanExporter.")
        # Fall back to ConsoleSpanExporter so traces print to stdout/logs and don't fail the app
        console_exporter = ConsoleSpanExporter()
        provider.add_span_processor(BatchSpanProcessor(console_exporter))

    _tracer = trace.get_tracer("edyssey.voyage")
    return _tracer

def get_tracer():
    global _tracer
    if _tracer is None:
        return init_telemetry()
    return _tracer
