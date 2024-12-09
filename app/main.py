import logging
from fastapi import FastAPI
from .api.routes import router

# Set up logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Create FastAPI application
app = FastAPI(title="Document OCR API")

# Include routers
app.include_router(router) 