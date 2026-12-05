from pydantic import BaseModel, Field

class InventoryCreate(BaseModel):
    product_id: str
    quantity: int = Field(ge=0)


class ReservationRequest(BaseModel):
    order_id: int
    product_id: str
    quantity: int = Field(gt=0)
