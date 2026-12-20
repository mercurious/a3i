cmake_minimum_required(VERSION 3.16)
project(Wingsuit LANGUAGES CXX)

find_package(Qt6 REQUIRED COMPONENTS Quick)
set(CMAKE_AUTOMOC ON)
add_executable(a3i-wingsuit main.cpp)
target_link_libraries(a3i-wingsuit PRIVATE Qt6::Quick)
