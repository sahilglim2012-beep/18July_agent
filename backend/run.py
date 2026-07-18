import uvicorn

if __name__ == "__main__":
    # Start the backend server on port 8000
    uvicorn.run("backend.app.main:app", host="127.0.0.1", port=8000, reload=True)
