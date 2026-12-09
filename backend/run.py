"""Local development server launcher ensuring Windows psycopg3 async compatibility."""

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        loop="app.core.loops:selector_loop_factory",
    )
