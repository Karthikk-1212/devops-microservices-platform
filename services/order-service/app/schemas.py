from pydantic import BaseModel, Field


class OrderCreate(BaseModel):
    customer_id: str = Field(min_length=1)
    product_id: str = Field(min_length=1)
    quantity: int = Field(gt=0)
    total_amount: float = Field(gt=0)


class OrderResponse(BaseModel):
    id: int
    customer_id: str
    product_id: str
    quantity: int
    total_amount: float
    status: str

    model_config = {"from_attributes": True}
