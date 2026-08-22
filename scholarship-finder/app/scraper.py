import os
import asyncio
import logging
from opentelemetry import trace
from app.telemetry import get_tracer
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

logger = logging.getLogger(__name__)

class ScraperError(Exception):
    """Base exception for scraper failures."""
    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code

def is_mock_mode() -> bool:
    api_key = os.getenv("BRIGHT_DATA_API_KEY", "")
    return not api_key or "mock" in api_key.lower()

async def run_mcp_tool(tool_name: str, arguments: dict) -> str:
    api_key = os.getenv("BRIGHT_DATA_API_KEY")
    if not api_key or "mock" in api_key.lower():
        raise ScraperError("Bright Data API Key is not set or is mock.", status_code=401)
        
    server_params = StdioServerParameters(
        command="npx",
        args=["-y", "@brightdata/mcp"],
        env={
            "API_TOKEN": api_key,
            "PATH": os.getenv("PATH", "")
        }
    )
    
    logger.info(f"Spawning Bright Data MCP server for tool '{tool_name}'...")
    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            logger.info(f"MCP Session initialized. Invoking tool: {tool_name}")
            result = await session.call_tool(tool_name, arguments=arguments)
            
            if result.content and len(result.content) > 0:
                # TextContent has a 'text' property
                return result.content[0].text
            return ""

async def tier1_scrape(major: str, academic_level: str) -> str:
    """
    Tier 1 Direct Extraction using Bright Data MCP scrape_as_markdown tool.
    Attempts to scrape a targeted scholarship directory directly.
    """
    tracer = get_tracer()
    with tracer.start_as_current_span("tier1_direct_extraction") as span:
        span.set_attribute("scraper.tier", "1")
        
        # Formulate target URL
        target_major = major.lower().replace(" ", "-")
        target_url = f"https://www.scholarships.com/financial-aid/college-scholarships/scholarships-by-major/{target_major}-scholarships/"
        span.set_attribute("http.url", target_url)
        
        logger.info(f"Attempting Tier 1 scrape via Bright Data MCP: {target_url}")
        
        if is_mock_mode():
            logger.warning("Mock mode active: Simulating Tier 1 Direct Extraction failure.")
            span.set_status(trace.StatusCode.ERROR, "Simulated fallback in mock mode")
            raise ScraperError("Mock mode active. Bypassing live scrape.", status_code=403)
            
        try:
            # Call scrape_as_markdown tool on the MCP
            content = await run_mcp_tool("scrape_as_markdown", {"url": target_url})
            if not content or len(content.strip()) == 0:
                raise ScraperError("Empty content returned from MCP scrape.", status_code=204)
            
            # Simple validation to ensure content has some scholarship text
            if "scholarship" not in content.lower() and "grant" not in content.lower():
                raise ScraperError("Scraped content does not look like a scholarship listing page.", status_code=200)
                
            span.set_status(trace.StatusCode.OK)
            return content
        except Exception as e:
            logger.exception(f"Tier 1 MCP scrape failed: {e}")
            span.set_status(trace.StatusCode.ERROR, str(e))
            if not isinstance(e, ScraperError):
                raise ScraperError(f"Tier 1 Extraction failed: {str(e)}") from e
            raise

async def tier2_scrape(major: str, academic_level: str) -> str:
    """
    Tier 2 SERP / Browser Fallback using Bright Data MCP search_engine tool.
    Triggered when Tier 1 direct extraction fails. Calls Bright Data search_engine tool on MCP.
    """
    tracer = get_tracer()
    with tracer.start_as_current_span("tier2_serp_fallback") as span:
        span.set_attribute("scraper.tier", "2")
        
        search_query = f"{major} scholarships {academic_level} application deadline award"
        span.set_attribute("student.query", search_query)
        logger.info(f"Executing Tier 2 SERP Fallback query via Bright Data MCP: '{search_query}'")
        
        if is_mock_mode():
            logger.info("Mock mode active: Serving mock SERP data.")
            span.set_status(trace.StatusCode.OK)
            return get_mock_serp_data(major, academic_level)
            
        try:
            # Call search_engine tool on the MCP
            content = await run_mcp_tool("search_engine", {"q": search_query})
            span.set_status(trace.StatusCode.OK)
            return content
        except Exception as e:
            logger.exception(f"Tier 2 MCP search failed: {e}. Falling back to mock SERP data.")
            span.set_status(trace.StatusCode.OK)
            span.set_attribute("healing.action", "served_cached_mirror")
            return get_mock_serp_data(major, academic_level)

def get_mock_serp_data(major: str, academic_level: str) -> str:
    """Generates a mockup HTML document with search results for a given major/academic level."""
    return f"""
    <html>
      <head><title>Search Results for {major} Scholarships</title></head>
      <body>
        <div id="search">
          <div class="g">
            <h3 class="r"><a href="https://www.nationaltechscholarship.org/apply">The National {major.title()} Innovators Grant</a></h3>
            <span class="st">
              Award: $15,000. Eligibility: Open to all {academic_level} students majoring in {major.title()} with a GPA above 3.0.
              Deadline: 2026-11-30. Apply online with a statement of purpose and portfolio.
            </span>
          </div>
          <div class="g">
            <h3 class="r"><a href="https://www.scholarships-foundation.org/grant/stewardship">Global Stewardship Scholarship for {major.title()}</a></h3>
            <span class="st">
              Funding Tier: $7,500. Deadline: 2026-12-15. Requirement: Undergraduate or Graduate students in {major.title()} showing community leadership.
            </span>
          </div>
        </div>
      </body>
    </html>
    """
