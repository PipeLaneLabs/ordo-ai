# Troubleshooting Guide

**Project:** Multi-Tier Agent Ecosystem  
**Version:** 1.0  
**Last Updated:** 2026-01-30

## Table of Contents

1. [Installation Issues](#installation-issues)
2. [Database Issues](#database-issues)
3. [Service Issues](#service-issues)
4. [Performance Issues](#performance-issues)
5. [Testing Issues](#testing-issues)
6. [Deployment Issues](#deployment-issues)

---

## Installation Issues

### Issue: Python Version Mismatch

**Symptoms:**
```
Error: Python 3.12 is required, but you have Python 3.11
```

**Solution:**
```bash
# Check Python version
python --version

# Install Python 3.12
# macOS (using Homebrew)
brew install python@3.12

# Ubuntu/Debian
sudo apt-get install python3.12 python3.12-venv

# Windows
# Download from https://www.python.org/downloads/

# Create virtual environment with Python 3.12
python3.12 -m venv venv
source venv/bin/activate
```

---

### Issue: Dependency Installation Fails

**Symptoms:**
```
ERROR: Could not find a version that satisfies the requirement
```

**Solution:**
```bash
# Upgrade pip
pip install --upgrade pip

# Clear pip cache
pip cache purge

# Install with verbose output
poetry install -vvv

# If specific package fails, install individually
pip install package_name==version
```

---

### Issue: Virtual Environment Not Activating

**Symptoms:**
```
(venv) prompt not appearing
```

**Solution:**
```bash
# macOS/Linux
source venv/bin/activate

# Windows (PowerShell)
venv\Scripts\Activate.ps1

# Windows (Command Prompt)
venv\Scripts\activate.bat

# Verify activation
which python  # Should show path to venv
```

---

## Database Issues

### Issue: PostgreSQL Connection Refused

**Symptoms:**
```
psycopg2.OperationalError: could not connect to server: Connection refused
```

**Solution:**
```bash
# Check if PostgreSQL is running
docker-compose ps postgres

# Start PostgreSQL
docker-compose up -d postgres

# Check PostgreSQL logs
docker-compose logs postgres

# Verify connection
psql -h localhost -U agent_user -d agent_ecosystem

# If using local PostgreSQL
# macOS
brew services start postgresql

# Ubuntu/Debian
sudo systemctl start postgresql

# Windows
# Start PostgreSQL service from Services app
```

---

### Issue: Database Already Exists

**Symptoms:**
```
ERROR: database "agent_ecosystem" already exists
```

**Solution:**
```bash
# Option 1: Drop and recreate
docker-compose down -v
docker-compose up -d postgres
bash scripts/init_db.sh

# Option 2: Use existing database
# Edit .env and change POSTGRES_DB to different name

# Option 3: Connect and drop manually
psql -h localhost -U postgres
DROP DATABASE agent_ecosystem;
\q
bash scripts/init_db.sh
```

---

### Issue: Migration Fails

**Symptoms:**
```
alembic.util.exc.CommandError: Can't locate revision identified by
```

**Solution:**
```bash
# Check migration files exist
ls -la migrations/versions/

# View migration history
alembic history --verbose

# Reset migrations (WARNING: Deletes data)
docker-compose down -v
docker-compose up -d postgres
bash scripts/init_db.sh
bash scripts/run_migrations.sh

# Check database state
psql -h localhost -U agent_user -d agent_ecosystem
SELECT * FROM alembic_version;
```

---

### Issue: Permission Denied on Database

**Symptoms:**
```
ERROR: permission denied for schema public
```

**Solution:**
```bash
# Connect as admin
psql -h localhost -U postgres -d agent_ecosystem

# Grant permissions
GRANT ALL PRIVILEGES ON SCHEMA public TO agent_user;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO agent_user;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO agent_user;

# Verify
\dp
```

---

## Service Issues

### Issue: Port Already in Use

**Symptoms:**
```
Address already in use
OSError: [Errno 48] Address already in use
```

**Solution:**
```bash
# Find process using port
lsof -i :8000

# Kill process
kill -9 <PID>

# Or use different port
docker-compose -f docker-compose.yml up -d -p 8001:8000

# Check all Docker ports
docker-compose ps
```

---

### Issue: Service Health Check Failing

**Symptoms:**
```
agent-api is unhealthy
```

**Solution:**
```bash
# Check service logs
docker-compose logs agent-api

# Verify health endpoint
curl http://localhost:8000/health

# Restart service
docker-compose restart agent-api

# Check resource limits
docker stats agent-api

# Increase memory if needed
# Edit docker-compose.yml and increase memory limit
```

---

### Issue: Redis Connection Failed

**Symptoms:**
```
redis.exceptions.ConnectionError: Error 111 connecting to localhost:6379
```

**Solution:**
```bash
# Check Redis is running
docker-compose ps redis

# Start Redis
docker-compose up -d redis

# Test connection
redis-cli ping

# Check Redis logs
docker-compose logs redis

# Verify Redis configuration
redis-cli CONFIG GET maxmemory
```

---

### Issue: MinIO Connection Failed

**Symptoms:**
```
minio.error.S3Error: The specified bucket does not exist
```

**Solution:**
```bash
# Check MinIO is running
docker-compose ps minio

# Start MinIO
docker-compose up -d minio

# Create bucket
docker-compose exec minio mc mb minio/agent-artifacts

# Verify bucket
docker-compose exec minio mc ls minio/

# Check MinIO logs
docker-compose logs minio
```

---

## Performance Issues

### Issue: Slow API Response

**Symptoms:**
```
Response time > 500ms
```

**Solution:**
```bash
# Check resource usage
docker stats

# View slow queries
docker-compose exec postgres psql -U agent_user -d agent_ecosystem
SELECT query, mean_time FROM pg_stat_statements ORDER BY mean_time DESC;

# Check database indexes
docker-compose exec postgres psql -U agent_user -d agent_ecosystem
\d workflows
```

---

### Issue: High Memory Usage

**Symptoms:**
```
Container killed due to memory limit
```

**Solution:**
```bash
# Check memory usage
docker stats

# Identify memory leaks
# Add memory profiling to code
import tracemalloc
tracemalloc.start()

# Increase Docker memory limit
# Edit docker-compose.yml:
# deploy:
#   resources:
#     limits:
#       memory: 4G

# Clear cache
docker-compose exec redis redis-cli FLUSHALL
```

---

### Issue: Slow Database Queries

**Symptoms:**
```
Query execution time > 1 second
```

**Solution:**
```bash
# Enable query logging
docker-compose exec postgres psql -U agent_user -d agent_ecosystem
ALTER SYSTEM SET log_min_duration_statement = 1000;
SELECT pg_reload_conf();

# View slow queries
docker-compose logs postgres | grep "duration:"

# Create indexes
docker-compose exec postgres psql -U agent_user -d agent_ecosystem
CREATE INDEX idx_workflows_status ON workflows(status);
CREATE INDEX idx_checkpoints_workflow ON checkpoints(workflow_id);

# Analyze query plan
EXPLAIN ANALYZE SELECT * FROM workflows WHERE status = 'running';
```

---

## Testing Issues

### Issue: Tests Fail with Import Error

**Symptoms:**
```
ModuleNotFoundError: No module named 'src'
```

**Solution:**
```bash
# Install package in development mode
pip install -e .

# Or set PYTHONPATH
export PYTHONPATH="${PYTHONPATH}:$(pwd)"

# Run tests from project root
cd /path/to/my-agent-team
pytest tests/

# Verify imports
python -c "import src; print(src.__file__)"
```

---

### Issue: Tests Timeout

**Symptoms:**
```
pytest.PytestUnraisedFunctionWarning: function "test_..." was not called
```

**Solution:**
```bash
# Increase timeout
pytest tests/ --timeout=300

# Run specific test with verbose output
pytest tests/unit/test_config.py -v -s

# Check for hanging processes
ps aux | grep pytest

# Kill hanging processes
pkill -f pytest
```

---

### Issue: Database Tests Fail

**Symptoms:**
```
psycopg2.OperationalError: could not connect to server
```

**Solution:**
```bash
# Ensure test database exists
docker-compose exec postgres psql -U postgres -c "CREATE DATABASE agent_ecosystem_test;"

# Run migrations for test database
POSTGRES_DB=agent_ecosystem_test bash scripts/run_migrations.sh

# Run tests with specific database
pytest tests/integration/ -v --db=agent_ecosystem_test

# Check test configuration
cat pytest.ini
```

---

## Deployment Issues

### Issue: Docker Build Fails

**Symptoms:**
```
ERROR: failed to solve with frontend dockerfile.v0
```

**Solution:**
```bash
# Check Dockerfile syntax
docker build -f Dockerfile --target development .

# View build logs
docker build -f Dockerfile --target development . --progress=plain

# Clear Docker cache
docker system prune -a

# Build with specific Python version
docker build --build-arg PYTHON_VERSION=3.12 -f Dockerfile .
```

---

### Issue: Docker Compose Up Fails

**Symptoms:**
```
ERROR: Service 'postgres' failed to build
```

**Solution:**
```bash
# Check docker-compose syntax
docker-compose config

# View detailed logs
docker-compose up --verbose

# Rebuild images
docker-compose build --no-cache

# Check Docker daemon
docker ps

# Restart Docker daemon
# macOS
osascript -e 'quit app "Docker"'
open -a Docker

# Linux
sudo systemctl restart docker
```

---

### Issue: Environment Variables Not Loaded

**Symptoms:**
```
GOOGLE_API_KEY is missing, and PRIMARY_LLM_PROVIDER is google
```

**Solution:**
```bash
# Verify .env file exists
ls -la .env

# Check .env format
cat .env

# Load environment variables
export $(cat .env | xargs)

# Check every variable, without showing any key
poetry run python scripts/validate_env.py

# In docker-compose, ensure env_file is set
# docker-compose.yml should have:
# env_file:
#   - .env
```

---

### Issue: SSL Certificate Error

**Symptoms:**
```
ssl.SSLError: [SSL: CERTIFICATE_VERIFY_FAILED]
```

**Solution:**
```bash
# For development only (NOT for production)
export PYTHONHTTPSVERIFY=0

# Or in code
import ssl
ssl._create_default_https_context = ssl._create_unverified_context

# For production, use proper certificates
# Update requirements to include certifi
pip install --upgrade certifi

# Check certificate
openssl s_client -connect api.example.com:443
```

---

## Getting Help

### Useful Commands

```bash
# View all logs
docker-compose logs -f

# View specific service logs
docker-compose logs -f agent-api

# Check service status
docker-compose ps

# Execute command in container
docker-compose exec agent-api bash

# View resource usage
docker stats

# Inspect container
docker inspect agent-api

# View network
docker network ls
docker network inspect agent-network
```

### Debug Mode

```bash
# Enable debug logging
export LOG_LEVEL=DEBUG

# Run with debug output
pytest tests/ -v -s --log-cli-level=DEBUG

# Python debugger
python -m pdb script.py

# Interactive shell
python -i -c "from src import config; print(config.settings)"
```

### Reporting Issues

When reporting issues, include:
1. Error message and stack trace
2. Steps to reproduce
3. Environment information:
   ```bash
   python --version
   docker --version
   docker-compose --version
   uname -a
   ```
4. Relevant logs:
   ```bash
   docker-compose logs > logs.txt
   ```
5. Configuration (without secrets):
   ```bash
   cat .env | grep -v KEY | grep -v PASSWORD
   ```

---

## Additional Resources

- [Docker Documentation](https://docs.docker.com/)
- [PostgreSQL Documentation](https://www.postgresql.org/docs/)
- [FastAPI Troubleshooting](https://fastapi.tiangolo.com/deployment/concepts/)
- [pytest Documentation](https://docs.pytest.org/)
- [Alembic Documentation](https://alembic.sqlalchemy.org/)
