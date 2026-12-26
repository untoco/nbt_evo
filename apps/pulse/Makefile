include $(NBT_SDK_DIR)/nbt-sdk.mk

FLAGS := -std=c++11 -O2 -Wall -Wextra -Werror -fno-exceptions -fno-rtti $(NBT_SDK_INC)

.PHONY: host native
host: $(NBT_SDK_FRONT_HOST_LIBS)
	$(CXX) $(FLAGS) test.cpp -o /tmp/pulse-test && /tmp/pulse-test
	$(CXX) $(FLAGS) -DPULSE_HOST main.cpp $^ $(NBT_SDK_HOST_LDLIBS) -o /out/pulse-host

native: $(NBT_SDK_FRONT_QNX_LIBS)
	$(NBT_QNX_CXX) $(NBT_QNX_CXXFLAGS) $(NBT_QNX_SDK_INC) $(FLAGS) -c main.cpp -o /tmp/pulse.o
	$(call nbt_qnx_link,/tmp/pulse,/tmp/pulse.o $^,$(NBT_SDK_QNX_LDLIBS))
	$(NBT_LLVM_BIN)/llvm-strip -o /out/pulse /tmp/pulse
	$(NBT_LLVM_BIN)/llvm-nm -D --defined-only /out/pulse | grep -qw kdMain
	readelf -hldW /out/pulse > /out/pulse.elf.txt
	grep -q 'Machine:.*ARM' /out/pulse.elf.txt
	grep -Fq '/usr/lib/ldqnx.so.2' /out/pulse.elf.txt
