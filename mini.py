import re
from datetime import datetime
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field, field_validator
from fastapi import FastAPI, Request, status, HTTPException
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder

app = FastAPI(
    title="Team Task Management API",
    description="Hệ thống API backend hiệu năng cao quản lý tiến độ và công việc nhóm.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

tasks_db: List[Dict[str, Any]] = [
    {
        "id": 1,
        "title": "Thiết kế cơ sở dữ liệu Shop AI",
        "description": "Xây dựng các lưu trữ bảng và stored procedure tối ưu hóa index",
        "assignee": "QuyDev",
        "priority": 1,
        "status": "todo",
        "created_at": "2026-07-01T09:50:00Z",
        "internal_notes": "Ghi chú nội bộ: Cần tối ưu hóa bảng chứa dữ liệu vector."
    }
]

current_id_tracker = 1


class TaskCreateSchema(BaseModel):
    title: str = Field(..., min_length=3, max_length=150)
    description: str = Field(...)
    assignee: str = Field(..., min_length=2)
    priority: int = Field(..., ge=1, le=5)

    class Config:
        json_schema_extra = {
            "example": {
                "title": "Thiết kế cơ sở dữ liệu Shop AI",
                "description": "Xây dựng các lưu trữ bảng và stored procedure tối ưu hóa index",
                "assignee": "QuyDev",
                "priority": 1
            }
        }


class TaskUpdateSchema(BaseModel):
    title: str = Field(..., min_length=3, max_length=150)
    description: str = Field(...)
    assignee: str = Field(..., min_length=2)
    priority: int = Field(..., ge=1, le=5)
    status: str = Field(...)

    @field_validator('status')
    @classmethod
    def validate_status_enum(cls, value: str) -> str:
        allowed_statuses = ['todo', 'in_progress', 'done']
        if value not in allowed_statuses:
            raise ValueError("Invalid status")
        return value

    class Config:
        json_schema_extra = {
            "example": {
                "title": "Thiết kế cơ sở dữ liệu Shop AI (Cập nhật)",
                "description": "Bổ sung thêm index cho các trường tìm kiếm",
                "assignee": "QuyDev",
                "priority": 2,
                "status": "in_progress"
            }
        }


class TaskPublicResponse(BaseModel):
    id: int
    title: str
    description: str
    assignee: str
    priority: int
    status: str
    created_at: str


def create_unified_error_response(
        status_code: int,
        message: str,
        error_code: str,
        technical_detail: str,
        path: str
) -> JSONResponse:
    envelope = {
        "statusCode": status_code,
        "message": message,
        "data": None,
        "error": f"{error_code}: {technical_detail}",
        "timestamp": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "path": path
    }
    return JSONResponse(status_code=status_code, content=jsonable_encoder(envelope))


@app.exception_handler(HTTPException)
async def custom_http_exception_handler(request: Request, exc: HTTPException):
    message = "Lỗi hệ thống"
    error_code = "ERR-GENERIC"
    technical_detail = str(exc.detail)

    if isinstance(exc.detail, dict):
        message = exc.detail.get("message", message)
        error_code = exc.detail.get("error_code", error_code)
        technical_detail = exc.detail.get("technical_detail", technical_detail)
    else:
        if exc.status_code == 404:
            message = "Lỗi: Không tìm thấy ID công việc yêu cầu trong hệ thống!"
            error_code = "ERR-TASK-04"
            technical_detail = "Resource missing error: Target task entity parameter [task_id] can not be located within current active database scope."

    return create_unified_error_response(
        status_code=exc.status_code,
        message=message,
        error_code=error_code,
        technical_detail=technical_detail,
        path=request.url.path
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = exc.errors()
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    message = "Lỗi: Dữ liệu đầu vào sai định dạng hoặc thiếu trường bắt buộc!"
    error_code = "ERR-VAL-422"
    technical_detail = "Gateway validation error: Input json parameters datatype hints mismatch or core required fields missing."

    for error in errors:
        loc = error.get("loc", [])
        msg_type = error.get("type", "")

        if "priority" in loc and ("ctx" in error and ("ge" in error["ctx"] or "le" in error["ctx"])):
            message = "Lỗi: Mức độ ưu tiên công việc không hợp lệ (Phải từ 1 đến 5)!"
            error_code = "ERR-TASK-02"
            technical_detail = "Validation error: Priority field numerical bounds limits constraint violation. Value must be ge=1 and le=5."
            break

        if "status" in loc and "value_error" in msg_type:
            status_code = status.HTTP_400_BAD_REQUEST
            message = "Lỗi: Trạng thái công việc cập nhật không đúng quy định!"
            error_code = "ERR-TASK-03"
            technical_detail = "Business logic error: Invalid task status value. Allowed enumerated selection list: ['todo', 'in_progress', 'done']."
            break

    return create_unified_error_response(
        status_code=status_code,
        message=message,
        error_code=error_code,
        technical_detail=technical_detail,
        path=request.url.path
    )


@app.exception_handler(Exception)
async def global_crash_exception_handler(request: Request, exc: Exception):
    return create_unified_error_response(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        message="Lỗi hệ thống nội bộ nghiêm trọng. Vui lòng liên hệ quản trị viên!",
        error_code="ERR-SERVER-500",
        technical_detail="Internal server runtime error execution blocked by security global protection layer.",
        path=request.url.path
    )


@app.get("/tasks/search", status_code=status.HTTP_200_OK)
async def search_tasks(keyword: Optional[str] = None, status: Optional[str] = None):
    results = []
    pattern = re.compile(re.escape(keyword), re.IGNORECASE) if keyword else None

    for task in tasks_db:
        if status and task["status"] != status:
            continue

        if pattern:
            match_title = pattern.search(task["title"])
            match_assignee = pattern.search(task["assignee"])
            if not (match_title or match_assignee):
                continue

        public_task = TaskPublicResponse(**task)
        results.append(public_task)

    return {
        "total": len(results),
        "tasks": results
    }


@app.post("/tasks", status_code=status.HTTP_201_CREATED)
async def create_task(task_in: TaskCreateSchema, request: Request):
    global current_id_tracker

    for task in tasks_db:
        if task["title"].strip().lower() == task_in.title.strip().lower():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "message": "Lỗi: Tiêu đề công việc này đã tồn tại trong nhóm!",
                    "error_code": "ERR-TASK-01",
                    "technical_detail": "Task conflict: Title field values duplicates an existing record in the temporary database storage."
                }
            )

    current_id_tracker += 1
    new_task_raw = {
        "id": current_id_tracker,
        "title": task_in.title,
        "description": task_in.description,
        "assignee": task_in.assignee,
        "priority": task_in.priority,
        "status": "todo",
        "created_at": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "internal_notes": "Ghi chú bảo mật khởi tạo tự động."
    }

    tasks_db.append(new_task_raw)
    public_data = TaskPublicResponse(**new_task_raw)

    return {
        "statusCode": 201,
        "message": "Tạo mới công việc nhóm thành công!",
        "data": public_data,
        "error": None,
        "timestamp": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "path": request.url.path
    }


@app.get("/tasks/{task_id}", response_model=TaskPublicResponse, status_code=status.HTTP_200_OK)
async def get_task_detail(task_id: int):
    task = next((t for t in tasks_db if t["id"] == task_id), None)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return TaskPublicResponse(**task)


@app.put("/tasks/{task_id}", status_code=status.HTTP_200_OK)
async def update_task(task_id: int, task_in: TaskUpdateSchema, request: Request):
    task_index = next((index for index, t in enumerate(tasks_db) if t["id"] == task_id), None)
    if task_index is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    original_task = tasks_db[task_index]

    updated_task_raw = {
        "id": original_task["id"],
        "title": task_in.title,
        "description": task_in.description,
        "assignee": task_in.assignee,
        "priority": task_in.priority,
        "status": task_in.status,
        "created_at": original_task["created_at"],
        "internal_notes": original_task.get("internal_notes", "")
    }

    tasks_db[task_index] = updated_task_raw
    public_data = TaskPublicResponse(**updated_task_raw)

    return {
        "statusCode": 200,
        "message": "Cập nhật thông tin tiến độ công việc thành công!",
        "data": public_data,
        "error": None,
        "timestamp": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "path": request.url.path
    }


@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(task_id: int):
    task_index = next((index for index, t in enumerate(tasks_db) if t["id"] == task_id), None)
    if task_index is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    tasks_db.pop(task_index)
    return None