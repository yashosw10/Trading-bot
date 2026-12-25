import asyncio
from strategy import StrategyEngine
from order_manager import OrderManager
import database
from loguru import logger

class GlobalEngine:
    def __init__(self, data_queue, broadcast_ws):
        self.data_queue = data_queue
        self.broadcast_ws = broadcast_ws
        self.user_engines = {}
        self.user_order_managers = {}
        self.user_queues = {}
        self.user_tasks = {}
        self.semaphore = asyncio.Semaphore(15)
        
    async def get_or_create_user_engine(self, user_id, shutdown_event):
        if user_id not in self.user_engines:
            logger.info(f"Spawning background StrategyEngine and OrderManager for User {user_id}")
            # Create user-specific queues
            u_data_queue = asyncio.Queue()
            u_order_queue = asyncio.Queue()
            self.user_queues[user_id] = u_data_queue
            
            # Instantiate user engines
            strat = StrategyEngine(data_queue=u_data_queue, order_queue=u_order_queue, user_id=user_id)
            async def user_broadcast(msg: str):
                await self.broadcast_ws(msg, user_id=user_id)
            om = OrderManager(order_queue=u_order_queue, broadcast_cb=user_broadcast, on_order_completed=strat.on_order_completed, user_id=user_id)
            
            self.user_engines[user_id] = strat
            self.user_order_managers[user_id] = om
            
            # Start their background tasks
            t1 = asyncio.create_task(strat.start(shutdown_event))
            t2 = asyncio.create_task(om.start(shutdown_event))
            self.user_tasks[user_id] = (t1, t2)
            
        return self.user_queues[user_id]

    async def start(self, shutdown_event):
        logger.info("Starting Global Engine Proxy for Multi-Tenant Mode...")
        while not shutdown_event.is_set():
            try:
                ticker = await asyncio.wait_for(self.data_queue.get(), timeout=1.0)
                active_users = await database.get_active_users()
                
                async def dispatch_to_user(uid):
                    async with self.semaphore:
                        q = await self.get_or_create_user_engine(uid, shutdown_event)
                        # Avoid queue bloat for a user
                        if q.qsize() < 10:
                            await q.put(ticker)
                        else:
                            logger.warning(f"User {uid} engine is falling behind! Dropping ticker.")
                
                await asyncio.gather(*[dispatch_to_user(uid) for uid in active_users], return_exceptions=True)
                self.data_queue.task_done()
            except asyncio.TimeoutError:
                pass
            except Exception as e:
                logger.exception(f"GlobalEngine error: {e}")
                pass
