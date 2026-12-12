# Start from a small official image that already has Python 3.12.
# "slim" means fewer extras, so the image is smaller and builds faster.
FROM python:3.12-slim

# The analysis runs "git clone", so the image needs the git program.
# --no-install-recommends skips optional extras; the last part deletes
# download leftovers so the image stays small.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

# Work inside a folder called /app from here on.
WORKDIR /app

# Copy only the list of Python packages first and install them.
# Doing this before copying the code means rebuilds are faster
# when only the code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Now copy the rest of the project (minus what .dockerignore lists).
COPY . .

# Start the server. Render tells us which port to use in $PORT;
# 0.0.0.0 means "accept visitors from outside the container".
# If PORT is not set (for example on your own Mac), use 10000.
CMD ["sh", "-c", "uvicorn server:app --host 0.0.0.0 --port ${PORT:-10000}"]
