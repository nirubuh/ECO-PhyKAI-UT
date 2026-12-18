# Minimal Zephyr application: Thingy:53 BMI270 gyroscope -> USB serial (CSV).
cmake_minimum_required(VERSION 3.20.0)
find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(thingy53_gyro)
target_sources(app PRIVATE src/main.c)
