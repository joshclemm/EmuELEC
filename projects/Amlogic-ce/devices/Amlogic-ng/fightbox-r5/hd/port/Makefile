s=upstream/src
src=$(s)/cpu/z80/z80.cpp \
      $(wildcard $(s)/cpu/i186/*.cpp $(s)/machine/leland/*.cpp) \
      $(s)/machine/code_marks.cpp $(s)/machine/test_machine.cpp $(s)/audio/mixer.cpp \
      $(s)/core/sha1.cpp $(s)/core/paths.cpp $(s)/track/custom_track.cpp \
      $(s)/track/track_field.cpp $(s)/track/track_picture.cpp \
      $(filter-out $(s)/present/shader_chain.cpp,$(wildcard $(s)/present/*.cpp)) \
      $(addprefix $(s)/recomp/,tcc.cpp runtime.cpp translate.cpp codemap.cpp z80_decode.cpp) \
      obj/loader.cpp obj/z80_sem_text.cpp
OBJS=$(addprefix obj/,$(src:.cpp=.o))
CXXFLAGS=-std=c++20 -O3 -mtune=cortex-a73 -Iport -I$(s) -Iobj -ffunction-sections -fdata-sections -MMD -MP -pthread
all: package/offroad-hd
core: $(OBJS)
obj/%.o: %.cpp
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -c $< -o $@
package/offroad-hd: obj/port/cabinet.o $(OBJS)
	$(CXX) -pthread -Wl,--gc-sections -o $@ $^ -lSDL2_image -lSDL2 -l:libminizip.a -lz -ldl
-include $(OBJS:.o=.d) obj/port/cabinet.d
