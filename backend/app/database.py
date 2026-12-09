"""
==========================================
DATABASE MODULE - Supabase Connection
==========================================
Kết nối và tương tác với Supabase PostgreSQL Database
==========================================
"""

import os
from typing import Optional, Dict, Any, List
from supabase import create_client, Client
from dotenv import load_dotenv
import logging
import pandas as pd

# Load environment variables
for ep in [
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../.env"),
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "../.env"),
    os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"),
    ".env"
]:
    if os.path.exists(ep):
        load_dotenv(dotenv_path=ep)
        break

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class DatabaseManager:
    """
    Manager class để quản lý kết nối và tương tác với Supabase
    
    Attributes:
        client (Client): Supabase client instance
        is_connected (bool): Trạng thái kết nối
    """
    
    _instance = None
    
    def __new__(cls):
        """Singleton pattern - đảm bảo chỉ có 1 instance"""
        if cls._instance is None:
            cls._instance = super(DatabaseManager, cls).__new__(cls)
            cls._instance.client = None
            cls._instance.is_connected = False
        return cls._instance
    
    def connect(self) -> bool:
        """
        Khởi tạo kết nối đến Supabase
        
        Returns:
            bool: True nếu kết nối thành công, False nếu thất bại
        """
        try:
            supabase_url = os.getenv("SUPABASE_URL")
            supabase_key = os.getenv("SUPABASE_KEY")
            
            if not supabase_url or not supabase_key:
                logger.error("Thiếu SUPABASE_URL hoặc SUPABASE_KEY trong environment variables")
                return False
            
            self.client = create_client(supabase_url, supabase_key)
            self.is_connected = True
            logger.info("✅ Kết nối Supabase thành công")
            return True
            
        except Exception as e:
            logger.error(f"❌ Lỗi kết nối Supabase: {str(e)}")
            self.is_connected = False
            return False
    
    def check_connection(self) -> bool:
        """
        Kiểm tra kết nối đang hoạt động. Tự động thử kết nối lại nếu trước đó bị mất kết nối.
        
        Returns:
            bool: True nếu kết nối OK
        """
        if not self.is_connected or not self.client:
            if not self.connect():
                return False
        
        try:
            # Thử query để kiểm tra
            result = self.client.table("repurchase_logs").select("id").limit(1).execute()
            self.is_connected = True
            return True
        except Exception as e:
            logger.warning(f"⚠️ Kết nối không ổn định: {str(e)}")
            self.is_connected = False
            return False
    
    def get_customer_transactions(self, customer_id: str) -> List[Dict[str, Any]]:
        """
        Lấy lịch sử giao dịch của một khách hàng từ raw_transactions.
        Nếu Supabase chưa có dữ liệu hoặc không kết nối được, tự động fallback sang file data/processed_data.csv.
        
        Args:
            customer_id: Customer_id cần tìm
            
        Returns:
            List các dict chứa thông tin giao dịch
        """
        clean_cid = str(customer_id).strip()
        if clean_cid.endswith('.0'):
            clean_cid = clean_cid[:-2]

        transactions = []
        
        if not self.is_connected:
            self.connect()
        
        if self.is_connected and self.client:
            try:
                result = self.client.table("raw_transactions") \
                    .select("*") \
                    .eq("customer_id", clean_cid) \
                    .order("order_date", desc=False) \
                    .execute()
                
                if result.data:
                    transactions = result.data
            except Exception as e:
                logger.warning(f"⚠️ Lỗi lấy transactions từ Supabase: {str(e)}")

        # Fallback sang local CSV nếu database rỗng hoặc chưa seed
        if not transactions:
            transactions = self._get_transactions_from_local_csv(clean_cid)
            
        return transactions

    def _get_transactions_from_local_csv(self, customer_id: str) -> List[Dict[str, Any]]:
        """
        Fallback: Đọc lịch sử giao dịch từ file data/processed_data.csv
        """
        try:
            if not hasattr(self, '_local_df') or self._local_df is None:
                current_dir = os.path.dirname(os.path.abspath(__file__))
                candidates = [
                    os.path.join(current_dir, "../../data/processed_data.csv"),
                    os.path.join(current_dir, "../data/processed_data.csv"),
                    os.path.join(current_dir, "data/processed_data.csv"),
                    "./data/processed_data.csv",
                    "../data/processed_data.csv",
                ]
                csv_path = None
                for p in candidates:
                    norm_p = os.path.normpath(p)
                    if os.path.exists(norm_p):
                        csv_path = norm_p
                        break

                if not csv_path:
                    logger.warning("⚠️ Không tìm thấy file processed_data.csv cho fallback local")
                    return []

                logger.info(f"📂 Đang tải dữ liệu fallback từ: {csv_path}")
                df = pd.read_csv(csv_path)
                csv_to_db_mapping = {
                    'Customer_id': 'customer_id',
                    'Order_id': 'order_id',
                    'Total_items': 'total_items',
                    'Log_items': 'log_items',
                    'Order_date': 'order_date',
                    'Order_value': 'order_value',
                    'Canceled_value': 'canceled_value',
                    'Order_n_categories': 'order_n_categories',
                    'Order_n_lines': 'order_n_lines',
                    'Is_canceled': 'is_canceled',
                    'Country': 'country'
                }
                df = df.rename(columns=csv_to_db_mapping)
                df['customer_id'] = df['customer_id'].astype(str).str.replace(r'\.0$', '', regex=True)
                self._local_df = df

            matched = self._local_df[self._local_df['customer_id'] == customer_id]
            if not matched.empty:
                logger.info(f"✅ Tìm thấy {len(matched)} giao dịch từ local CSV cho KH {customer_id}")
                records = matched.to_dict('records')
                for r in records:
                    if 'order_date' in r:
                        r['order_date'] = str(r['order_date'])
                return records
            return []
        except Exception as e:
            logger.error(f"❌ Lỗi khi đọc local CSV fallback: {str(e)}")
            return []
    
    def save_prediction(self, data: Dict[str, Any]) -> Optional[str]:
        """
        Lưu kết quả dự báo vào bảng repurchase_logs
        
        Args:
            data: Dict chứa thông tin dự báo
            
        Returns:
            str: ID của record đã tạo, hoặc None nếu lỗi
        """
        if not self.is_connected:
            self.connect()
        
        if not self.is_connected:
            logger.warning("⚠️ Không thể lưu prediction - Database không kết nối")
            return None
        
        try:
            result = self.client.table("repurchase_logs").insert(data).execute()
            
            if result.data and len(result.data) > 0:
                prediction_id = result.data[0].get('id')
                logger.info(f"✅ Đã lưu prediction: {prediction_id}")
                return prediction_id
            
            return None
            
        except Exception as e:
            logger.error(f"❌ Lỗi lưu prediction: {str(e)}")
            return None
    
    def get_predictions_history(self, page: int = 1, page_size: int = 20) -> Dict[str, Any]:
        """
        Lấy lịch sử các lượt dự báo với pagination
        
        Args:
            page: Số trang (bắt đầu từ 1)
            page_size: Số records mỗi trang
            
        Returns:
            Dict chứa count, data
        """
        if not self.is_connected:
            self.connect()
        
        if not self.is_connected:
            return {"count": 0, "data": []}
        
        try:
            # Tính range
            start = (page - 1) * page_size
            end = start + page_size - 1
            
            # Query với range
            result = self.client.table("repurchase_logs") \
                .select("*", count="exact") \
                .order("created_at", desc=True) \
                .range(start, end) \
                .execute()
            
            count = result.count if hasattr(result, 'count') else len(result.data)
            
            return {
                "count": count,
                "data": result.data if result.data else []
            }
            
        except Exception as e:
            logger.error(f"❌ Lỗi lấy history: {str(e)}")
            return {"count": 0, "data": []}
    
    def get_prediction_by_id(self, prediction_id: str) -> Optional[Dict[str, Any]]:
        """
        Lấy chi tiết một lượt dự báo theo ID
        
        Args:
            prediction_id: UUID của dự báo
            
        Returns:
            Dict chứa thông tin hoặc None
        """
        if not self.is_connected:
            self.connect()
        
        if not self.is_connected:
            return None
        
        try:
            result = self.client.table("repurchase_logs") \
                .select("*") \
                .eq("id", prediction_id) \
                .single() \
                .execute()
            
            return result.data if result.data else None
            
        except Exception as e:
            logger.error(f"❌ Lỗi lấy prediction: {str(e)}")
            return None


# Global instance
db_manager = DatabaseManager()


def get_db() -> DatabaseManager:
    """
    Dependency để lấy DatabaseManager instance
    
    Usage trong FastAPI:
        @app.get("/some-endpoint")
        async def some_endpoint(db: DatabaseManager = Depends(get_db)):
            ...
    """
    return db_manager


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def init_database() -> bool:
    """
    Khởi tạo kết nối database khi startup
    
    Returns:
        bool: True nếu thành công
    """
    return db_manager.connect()


def check_db_health() -> bool:
    """
    Kiểm tra sức khỏe database connection
    
    Returns:
        bool: True nếu OK
    """
    return db_manager.check_connection()


# ==========================================
# TEST
# ==========================================
if __name__ == "__main__":
    print("Testing Database Connection...")
    
    # Test connection
    success = init_database()
    
    if success:
        print("✅ Kết nối thành công!")
        
        # Test lấy sample data
        sample = db_manager.get_predictions_history(page=1, page_size=3)
        print(f"📊 Sample predictions: {len(sample['data'])} records")
    else:
        print("❌ Kết nối thất bại!")
