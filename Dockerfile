# Apify Python Actor with Playwright — based on the official
# apify/actor-python-playwright template (Chromium preinstalled).
FROM apify/actor-python-playwright:3.13

# Install dependencies.
COPY requirements.txt ./requirements.txt
RUN echo "PIP version: $(pip --version)" \
    && pip install --no-cache-dir -r requirements.txt

# Copy the Actor source code.
COPY . ./

# Run the Actor.
CMD ["python", "-m", "src"]
