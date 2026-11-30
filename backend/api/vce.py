"""API endpoints for VCE Pali e-Gram operations, wallets, dept claims, and Rojmel."""
from typing import List, Optional
from fastapi import APIRouter, Query, status
from backend.schemas.vce import (
    DeptWorkOrderCreate,
    DeptWorkOrderResponse,
    DeptWorkOrderUpdate,
    PanchayatProfileResponse,
    PanchayatProfileUpdate,
    PanchayatRemittanceCreate,
    PanchayatRemittanceResponse,
    PortalWalletCreate,
    PortalWalletResponse,
    RojmelDayCloseCreate,
    RojmelDayCloseResponse,
    RojmelSummary,
    ServiceCatalogItem,
    WalletTopupRequest,
    WalletTransactionResponse,
)
from backend.services.vce_service import VceService

router = APIRouter(prefix="/vce", tags=["VCE Pali Operations"])
service = VceService()

# Standard Gujarat e-Gram Service Catalog
GUJARAT_SERVICES_CATALOG = [
    {
        "id": "anyror-7-12",
        "category": "AnyRoR Land Records (7/12 & 8-A)",
        "name": "7/12 & 8-A Land Record Copy",
        "name_gu": "7/12 & 8-A RoR Land Extract",
        "portal": "AnyRoR",
        "standard_fee": 2500,       # ₹25.00
        "portal_cost": 500,         # ₹5.00 deducted from AnyRoR
        "panchayat_share": 500,     # ₹5.00 to Gram Panchayat
        "vce_commission": 1500,     # ₹15.00 VCE net earning
        "description": "Digitally signed Record of Rights (RoR) 7/12 & 8A extracts from AnyRoR portal"
    },
    {
        "id": "anyror-vf6",
        "category": "AnyRoR Land Records (7/12 & 8-A)",
        "name": "VF-6 Mutation Entry (Hak Patrak)",
        "name_gu": "Village Form No. 6 Mutation Copy",
        "portal": "AnyRoR",
        "standard_fee": 3000,
        "portal_cost": 500,
        "panchayat_share": 500,
        "vce_commission": 2000,
        "description": "Mutation entry and land rights change record printout"
    },
    {
        "id": "dg-income",
        "category": "Digital Gujarat Certificates",
        "name": "Income Certificate",
        "name_gu": "Income Certificate (Digital Gujarat)",
        "portal": "Digital Gujarat",
        "standard_fee": 5000,       # ₹50.00
        "portal_cost": 2000,        # ₹20.00 portal deduction
        "panchayat_share": 500,
        "vce_commission": 2500,
        "description": "Online application with Talati verification and digital certificate printout"
    },
    {
        "id": "dg-caste",
        "category": "Digital Gujarat Certificates",
        "name": "Caste Certificate (SC/ST/SEBC/EWS)",
        "name_gu": "Caste Certificate Issuance",
        "portal": "Digital Gujarat",
        "standard_fee": 5000,
        "portal_cost": 2000,
        "panchayat_share": 500,
        "vce_commission": 2500,
        "description": "Social justice department caste certificate issuance"
    },
    {
        "id": "dg-ncl",
        "category": "Digital Gujarat Certificates",
        "name": "Non-Creamy Layer (NCL) Certificate",
        "name_gu": "SEBC NCL Appendix-4 Certificate",
        "portal": "Digital Gujarat",
        "standard_fee": 5000,
        "portal_cost": 2000,
        "panchayat_share": 500,
        "vce_commission": 2500,
        "description": "OBC/SEBC Non-Creamy Layer certificate for employment and education"
    },
    {
        "id": "pension-widow",
        "category": "Digital Gujarat Certificates",
        "name": "Widow Pension Scheme (Ganga Swarupa)",
        "name_gu": "Widow Pension Scheme Application",
        "portal": "Digital Gujarat",
        "standard_fee": 7000,
        "portal_cost": 0,
        "panchayat_share": 1000,
        "vce_commission": 6000,
        "description": "Monthly pension support scheme application for widows"
    },
    {
        "id": "pension-vrudh",
        "category": "Digital Gujarat Certificates",
        "name": "Old Age Pension Scheme (Niradhar Vrudh)",
        "name_gu": "Elderly Pension Assistance Application",
        "portal": "Digital Gujarat",
        "standard_fee": 7000,
        "portal_cost": 0,
        "panchayat_share": 1000,
        "vce_commission": 6000,
        "description": "Old-age financial assistance scheme application for elderly citizens"
    },
    {
        "id": "ikhedut-subsidy",
        "category": "Farmer & iKhedut / PM-Kisan",
        "name": "iKhedut Scheme Subsidy Application",
        "name_gu": "iKhedut Subsidy (Fencing, Pipeline, Drip)",
        "portal": "iKhedut",
        "standard_fee": 6000,
        "portal_cost": 0,
        "panchayat_share": 1000,
        "vce_commission": 5000,
        "description": "Subsidy application for tractors, solar pumps, fencing, pipeline, and machinery"
    },
    {
        "id": "ikhedut-msp",
        "category": "Farmer & iKhedut / PM-Kisan",
        "name": "MSP Crop Procurement Registration",
        "name_gu": "MSP Farmer Crop Registration",
        "portal": "e-Samridhi",
        "standard_fee": 5000,
        "portal_cost": 0,
        "panchayat_share": 1000,
        "vce_commission": 4000,
        "description": "Government minimum support price procurement farmer registration"
    },
    {
        "id": "pm-kisan-ekyc",
        "category": "Farmer & iKhedut / PM-Kisan",
        "name": "PM-Kisan Samman Nidhi e-KYC",
        "name_gu": "PM-Kisan Biometric & OTP e-KYC",
        "portal": "PM-Kisan",
        "standard_fee": 3000,
        "portal_cost": 0,
        "panchayat_share": 0,
        "vce_commission": 3000,
        "description": "Biometric fingerprint / OTP e-KYC verification for ₹6,000 yearly farmer aid"
    },
    {
        "id": "ration-new",
        "category": "Civil Supplies & Ration Card",
        "name": "New Ration Card Application",
        "name_gu": "New NFSA Ration Card Online Form",
        "portal": "Digital Gujarat",
        "standard_fee": 7000,
        "portal_cost": 2000,
        "panchayat_share": 1000,
        "vce_commission": 4000,
        "description": "Application for new barcoded/NFSA ration card"
    },
    {
        "id": "ration-edit",
        "category": "Civil Supplies & Ration Card",
        "name": "Ration Card Member Addition / Deletion",
        "name_gu": "Ration Card Member Modification",
        "portal": "Digital Gujarat",
        "standard_fee": 5000,
        "portal_cost": 2000,
        "panchayat_share": 500,
        "vce_commission": 2500,
        "description": "Add new born or spouse, or remove deceased/transferred member"
    },
    {
        "id": "ration-split",
        "category": "Civil Supplies & Ration Card",
        "name": "Ration Card Separation / Split",
        "name_gu": "Ration Card Division Application",
        "portal": "Digital Gujarat",
        "standard_fee": 7000,
        "portal_cost": 2000,
        "panchayat_share": 1000,
        "vce_commission": 4000,
        "description": "Splitting joint ration card into independent household card"
    },
    {
        "id": "panchayat-pedhinama",
        "category": "Panchayat & Civic Services",
        "name": "Pedhinama / Family Tree Affidavit",
        "name_gu": "Genealogical Heirship Affidavit & Panchnama",
        "portal": "Panchayat",
        "standard_fee": 10000,
        "portal_cost": 0,
        "panchayat_share": 2000,
        "vce_commission": 8000,
        "description": "Affidavit, genealogical table verification, and Talati sign workflow"
    },
    {
        "id": "panchayat-birth-death",
        "category": "Panchayat & Civic Services",
        "name": "Birth / Death Certificate Copy",
        "name_gu": "Civil Registration Certificate Copy",
        "portal": "e-Gram",
        "standard_fee": 3000,
        "portal_cost": 500,
        "panchayat_share": 1000,
        "vce_commission": 1500,
        "description": "Official civil registration certified certificate copy"
    },
    {
        "id": "health-ayushman",
        "category": "Identity & Ayushman Card",
        "name": "Ayushman Bharat PM-JAY Card (₹10 Lakh Cover)",
        "name_gu": "Ayushman Card Biometric e-KYC & PVC Print",
        "portal": "BIS Portal",
        "standard_fee": 4000,
        "portal_cost": 0,
        "panchayat_share": 500,
        "vce_commission": 3500,
        "description": "Biometric verification and PVC plastic card delivery"
    },
    {
        "id": "election-voter",
        "category": "Identity & Ayushman Card",
        "name": "Voter ID Form 6/7/8 Registration",
        "name_gu": "Voter Identity Card Application & Correction",
        "portal": "Voter Portal",
        "standard_fee": 3000,
        "portal_cost": 0,
        "panchayat_share": 500,
        "vce_commission": 2500,
        "description": "New voter registration and correction submission"
    },
    {
        "id": "utility-electricity",
        "category": "Utility Bills & CSC Services",
        "name": "Electricity Bill Payment (Discom)",
        "name_gu": "Power Bill Collection & Receipt",
        "portal": "CSC / Discom",
        "standard_fee": 1000,       # ₹10.00 service fee
        "portal_cost": 0,
        "panchayat_share": 0,
        "vce_commission": 1000,
        "description": "Online power bill collection with printed acknowledgment receipt"
    },
    {
        "id": "govt-survey-unit",
        "category": "State Dept Work Orders (₹20/Unit)",
        "name": "State Dept Survey / Data Entry (₹20/Unit)",
        "name_gu": "Government Survey Task (₹20/Unit Rate)",
        "portal": "Dept Portal",
        "standard_fee": 2000,       # Mandated ₹20.00 per unit
        "portal_cost": 0,
        "panchayat_share": 0,
        "vce_commission": 2000,
        "description": "Chief Minister resolution mandated minimum ₹20/unit state department assignment"
    }
]


# ---------------------------------------------------------------------------
# Services Catalog
# ---------------------------------------------------------------------------
@router.get("/services-catalog", response_model=List[ServiceCatalogItem])
def get_services_catalog():
    """Returns the official pre-configured Gujarat e-Gram service catalog."""
    return GUJARAT_SERVICES_CATALOG


# ---------------------------------------------------------------------------
# Gram Panchayat Center Profile
# ---------------------------------------------------------------------------
@router.get("/profile", response_model=PanchayatProfileResponse)
def get_panchayat_profile():
    """Fetches the current Gram Panchayat center details."""
    return service.get_profile()


@router.put("/profile", response_model=PanchayatProfileResponse)
def update_panchayat_profile(payload: PanchayatProfileUpdate):
    """Updates the Gram Panchayat center details."""
    return service.update_profile(payload)


# ---------------------------------------------------------------------------
# Portal Wallets
# ---------------------------------------------------------------------------
@router.get("/wallets", response_model=List[PortalWalletResponse])
def get_portal_wallets():
    """Lists all portal wallets with balance and low balance warnings."""
    return service.get_wallets()


@router.post("/wallets", response_model=PortalWalletResponse, status_code=status.HTTP_201_CREATED)
def create_portal_wallet(payload: PortalWalletCreate):
    """Creates a new portal wallet."""
    return service.create_wallet(payload)


@router.post("/wallets/{wallet_id}/topup", response_model=PortalWalletResponse)
def topup_portal_wallet(wallet_id: int, payload: WalletTopupRequest):
    """Recharges a portal wallet and logs the transaction."""
    return service.topup_wallet(wallet_id, payload)


@router.get("/wallets/{wallet_id}/transactions", response_model=List[WalletTransactionResponse])
def get_wallet_transactions(wallet_id: int, limit: int = 50):
    """Lists transactions for a specific portal wallet."""
    return service.get_wallet_transactions(wallet_id, limit=limit)


# ---------------------------------------------------------------------------
# Department Work Orders (Mandated ₹20/unit)
# ---------------------------------------------------------------------------
@router.get("/dept-orders", response_model=List[DeptWorkOrderResponse])
def get_dept_work_orders():
    """Lists all state department bulk work orders."""
    return service.get_dept_orders()


@router.post("/dept-orders", response_model=DeptWorkOrderResponse, status_code=status.HTTP_201_CREATED)
def create_dept_work_order(payload: DeptWorkOrderCreate):
    """Creates a new state department task order."""
    return service.create_dept_order(payload)


@router.put("/dept-orders/{order_id}", response_model=DeptWorkOrderResponse)
def update_dept_work_order(order_id: int, payload: DeptWorkOrderUpdate):
    """Updates progress, unit rate, or payment receipt for a department order."""
    return service.update_dept_order(order_id, payload)


@router.delete("/dept-orders/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dept_work_order(order_id: int):
    """Deletes a department work order."""
    service.delete_dept_order(order_id)
    return None


# ---------------------------------------------------------------------------
# Gram Panchayat Remittances (Settlement of Panchayat Share Payable)
# ---------------------------------------------------------------------------
@router.get("/panchayat-remittances", response_model=List[PanchayatRemittanceResponse])
def get_panchayat_remittances(limit: int = 50):
    """Lists historical remittances made to the Gram Panchayat."""
    return service.get_remittances(limit=limit)


@router.post("/panchayat-remittances", response_model=PanchayatRemittanceResponse, status_code=status.HTTP_201_CREATED)
def create_panchayat_remittance(payload: PanchayatRemittanceCreate):
    """Records a royalty / revenue share payment to the Gram Panchayat with Talati receipt."""
    return service.create_remittance(payload)


# ---------------------------------------------------------------------------
# Rojmel Day Closing & Cash Denomination Reconciliations
# ---------------------------------------------------------------------------
@router.get("/rojmel/close-day/{date_str}", response_model=Optional[RojmelDayCloseResponse])
def get_rojmel_day_close(date_str: str):
    """Fetches day close information and physical cash breakdown for a date."""
    return service.get_rojmel_day_close(date_str)


@router.post("/rojmel/close-day", response_model=RojmelDayCloseResponse)
def close_rojmel_day(payload: RojmelDayCloseCreate):
    """Closes and locks the daily cash book with physical currency count and variance tracking."""
    return service.close_rojmel_day(payload)


# ---------------------------------------------------------------------------
# Daily Rojmel (Daily Cash Book)
# ---------------------------------------------------------------------------
@router.get("/rojmel", response_model=RojmelSummary)
def get_daily_rojmel(target_date: Optional[str] = Query(None, description="Date in YYYY-MM-DD format")):
    """Calculates traditional Gujarat e-Gram Rojmel (Daily Cash Book) for the given date."""
    return service.get_daily_rojmel(target_date=target_date)
