#ifndef _VL53L1_PLATFORM_USER_DEFINES_H_
#define _VL53L1_PLATFORM_USER_DEFINES_H_

#define DISABLE_WARNINGS() ((void)0)
#define ENABLE_WARNINGS() ((void)0)
#define WARN_OVERRIDE_STATUS(function_id) ((void)(function_id))

#define VL53L1_TUNINGPARM_PUBLIC_PAGE_BASE_ADDRESS 0x8000U
#define VL53L1_TUNINGPARM_PRIVATE_PAGE_BASE_ADDRESS 0xC000U

#define VL53L1DevStructGetLLDriverHandle(Dev) (&((Dev)->Data.LLData))
#define VL53L1DevStructGetLLResultsHandle(Dev) (&((Dev)->Data.llresults))

#endif /* _VL53L1_PLATFORM_USER_DEFINES_H_ */
