#ifndef APP_I2C_PROBE_H
#define APP_I2C_PROBE_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

extern volatile uint8_t i2c_found_count;
extern volatile uint8_t i2c_first_addr;
extern volatile uint8_t i2c_found_addrs[8];
extern volatile uint32_t i2c_scan_error_count;

void AppI2CProbe_Init(void);

#ifdef __cplusplus
}
#endif

#endif /* APP_I2C_PROBE_H */
