#ifndef _VL53L1_PLATFORM_LOG_H_
#define _VL53L1_PLATFORM_LOG_H_

#define VL53L1_TRACE_MODULE_API 0
#define VL53L1_TRACE_MODULE_CORE 1
#define VL53L1_TRACE_MODULE_REGISTERS 2
#define VL53L1_TRACE_FUNCTION_NONE 0
#define VL53L1_TRACE_LEVEL_ALL 0
#define VL53L1_TRACE_LEVEL_DEBUG 0

#define _LOG_FUNCTION_START(module, fmt, ...) ((void)0)
#define _LOG_FUNCTION_END(module, status, ...) ((void)0)
#define _LOG_FUNCTION_END_FMT(module, status, fmt, ...) ((void)0)
#define _LOG_TRACE_PRINT(module, level, function, ...) ((void)0)

#endif /* _VL53L1_PLATFORM_LOG_H_ */
