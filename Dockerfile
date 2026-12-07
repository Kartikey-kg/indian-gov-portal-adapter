FROM public.ecr.aws/lambda/python:3.11

COPY requirements.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt

COPY src/ ${LAMBDA_TASK_ROOT}/src/
COPY tests/fixtures/ ${LAMBDA_TASK_ROOT}/tests/fixtures/

CMD ["src.lambda_handler.lambda_handler"]
