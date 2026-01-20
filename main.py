import asyncio
import argparse
import logging
import sys
import signal

from config.settings import settings
from config.logging_config import setup_logging
from core.client import GitHubClient
from core.crawler import RepoCrawler
from storage.database import init_db, dispose_engines
from storage.vector_store import vector_store

# Setup structured logging
logger = setup_logging()

async def shutdown(signal_name, loop):
    """Graceful shutdown handler for signals."""
    logger.info(f"🛑 Received {signal_name}, shutting down...")
    
    # Cancel all running tasks
    tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    for task in tasks:
        task.cancel()
    
    logger.info(f"Cancelled {len(tasks)} outstanding tasks")

async def run_crawl(owner: str, repo: str):
    """
    Main execution context.
    """
    # 1. Initialize Infrastructure
    logger.info("🔧 Initializing Database Schema...")
    init_db()  # Creates tables if missing (Sync check)

    # 2. Setup Client
    client = GitHubClient()
    
    crawler = None
    try:
        # 3. Start Crawl
        crawler = RepoCrawler(owner, repo, client)
        await crawler.run()
        
    except asyncio.CancelledError:
        logger.warning("⚠️ Crawl cancelled by user request.")
    except Exception as e:
        logger.exception(f"🔥 Critical Failure: {e}")
        sys.exit(1)
    finally:
        # 4. Resource Cleanup (Guaranteed execution)
        logger.info("🧹 Cleaning up resources...")
        
        await client.close()
        
        # Save Vector Store state one last time
        vector_store.save()
        vector_store.cleanup()
        
        # Close DB connections
        await dispose_engines()
        
        logger.info("👋 Shutdown complete.")

def main():
    # 1. Argument Parsing
    parser = argparse.ArgumentParser(
        description="GitHub Repository Crawler & Analyzer",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument(
        "repo", 
        help="Repository in format 'owner/repo' (e.g., fastapi/fastapi)"
    )
    args = parser.parse_args()

    # Validate Input
    if "/" not in args.repo:
        logger.error("❌ Invalid format. Use 'owner/repo'")
        sys.exit(1)

    owner, repo_name = args.repo.split("/", 1)

    # 2. Async Loop Setup with Signal Handlers
    # Windows has limited signal support in asyncio, so we handle basic Try/Except
    if sys.platform == "win32":
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(run_crawl(owner, repo_name))
        except KeyboardInterrupt:
            # Handle Ctrl+C on Windows
            pass 
        finally:
            loop.close()
    else:
        # Unix/Linux Signal Handling
        try:
            asyncio.run(run_crawl(owner, repo_name))
        except KeyboardInterrupt:
            # Standard Python exit
            pass

if __name__ == "__main__":
    main()