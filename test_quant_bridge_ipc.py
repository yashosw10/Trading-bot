import time
from loguru import logger
import quant_bridge

def main():
    logger.info("Setting up Mock C++ Quant Bridge Test...")
    
    if quant_bridge._process is None:
        logger.error("C++ process not found! Is it compiled?")
        return
        
    prices = [60000.0 + i for i in range(25)]
    
    logger.info("Test 1: Normal Signal Generation")
    res1 = quant_bridge.get_quant_signal(prices, 20)
    logger.info(f"Result 1: {res1}")
    
    logger.info("Test 2: Forcefully Kill C++ Process")
    # Kill the underlying process
    quant_bridge._process.terminate()
    quant_bridge._process.wait()
    logger.info("Process killed.")
    
    logger.info("Test 3: Signal Generation with Dead Process")
    res2 = quant_bridge.get_quant_signal(prices, 20)
    logger.info(f"Result 2 (Fallback): {res2}")
    
    logger.info(f"Final _process state: {quant_bridge._process}")

if __name__ == "__main__":
    main()
