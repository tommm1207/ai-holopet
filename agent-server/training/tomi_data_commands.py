"""Hand-written Vietnamese commands for Tomi's offline model: what people say -> which tool to call.

One utterance per line. `build_dataset.py` turns every line into a full conversation (system prompt, tool call,
tool result, spoken reply). Do not copy sentences from holdout_cases.py or eval_suite.py: the build refuses them.
"""

from __future__ import annotations

# --- pc_hid_action ---------------------------------------------------------------------------------------
HID: dict[str, str] = {
    "wake": """
bật cái laptop lên cho mình với
mở máy tính lên đi Tomi
gọi con laptop dậy giùm mình
máy tính ngủ rồi, đánh thức nó dậy giúp mình
mình sắp ngồi vào bàn, bật PC trước đi
khởi động màn hình máy tính lại nào
wake laptop đi bạn
cho máy tính thức dậy đi
laptop đang sleep, bật lên giùm
Tomi ơi bật máy lên mình làm việc
bật máy bàn lên hộ mình cái
mở nguồn PC giúp mình nhé
dựng cái máy tính dậy đi bạn ơi
""",
    "lock": """
khóa máy lại giúp mình
mình ra ngoài chút, khóa laptop nha
khóa PC đi Tomi
khóa cái máy tính lại hộ mình
đi ăn trưa đây, khóa màn hình lại đi
lock máy giùm mình cái
mình đi họp, nhớ khóa máy tính giúp nhé
bấm Win L cho mình
có người tới, khóa màn hình nhanh lên
khóa máy lại kẻo ai nghịch
để màn hình khóa đi bạn
lock laptop lại dùm mình nha
cho máy về màn hình đăng nhập đi
""",
    "sleep": """
cho laptop đi ngủ đi
tắt màn hình máy tính giùm mình
mình nghỉ rồi, cho PC sleep nhé
cho cái máy tính ngủ luôn đi Tomi
xong việc rồi, cho máy nghỉ đi bạn
chuyển laptop sang chế độ ngủ giúp mình
tắt màn hình đi cho đỡ chói
sleep máy giùm mình cái
hết giờ làm rồi, cho máy tính ngủ thôi
đưa PC về chế độ sleep nha
cho con laptop chợp mắt chút đi
máy để không nãy giờ, cho nó ngủ đi
""",
    "play_pause": """
phát nhạc tiếp đi
dừng bài hát này lại chút
tạm dừng video đang chạy giùm mình
bật nhạc lên đi Tomi
cho nhạc chạy tiếp nha
ngưng nhạc giúp mình, mình nghe điện thoại
pause nhạc cái nào
mở nhạc lên nghe cho đỡ buồn
dừng Spotify lại đi bạn
bấm play giùm mình
cho video chạy tiếp đi
tạm ngưng podcast một lát nhé
nhạc đang tắt, bật lại hộ mình
""",
    "vol_up": """
cho loa to lên chút đi
tăng tiếng máy tính lên giùm mình
nhỏ quá, vặn to lên đi Tomi
nghe không rõ, tăng volume lên nha
mở loa lớn hơn một tí
tăng âm thanh lên giúp mình với
tiếng bé quá bạn ơi, cho lớn lên
volume up đi bạn
kéo âm lượng máy lên một nấc
cho nhạc to thêm chút nữa
âm lượng thấp quá, nâng lên nhé
vặn loa lên hộ mình cái
""",
    "vol_down": """
vặn nhỏ nhạc xuống giùm mình
loa ồn quá, giảm bớt đi
cho nhỏ tiếng máy lại chút nha
giảm volume xuống đi Tomi
to quá rồi, hạ âm lượng xuống
khuya rồi, mở nhỏ thôi bạn ơi
bớt tiếng loa lại giúp mình
hạ loa xuống một nấc nhé
nhạc lớn quá, vặn bé lại đi
volume down cái nào
cho âm thanh nhỏ xuống tí
giảm tiếng video lại hộ mình
""",
    "mute": """
tắt tiếng máy tính đi
mute giùm mình cái
tắt loa laptop giúp mình, mình vào họp
cho máy im tiếng đi Tomi
đang họp, tắt hết âm thanh máy nhé
bỏ tiếng máy tính đi bạn
tắt âm thanh PC hộ mình
mute máy lại nha, em bé đang ngủ
ngắt tiếng loa giùm mình với
tắt tiếng laptop ngay giúp mình
bật tiếng lại cho mình
bỏ mute máy tính đi bạn
""",
}

HID_REPLY: dict[str, list[str]] = {
    "wake": [
        "Mình gửi tín hiệu đánh thức máy rồi nha, bạn chờ vài giây cho màn hình sáng lên.",
        "Xong, mình vừa gọi máy dậy. Nếu lát nữa màn hình vẫn tối thì bạn nhấn thử nút nguồn giúp mình nhé.",
        "Mình đã gửi lệnh bật máy rồi, chuẩn bị làm việc thôi!",
    ],
    "lock": [
        "Mình khóa máy rồi nha, bạn cứ yên tâm đi.",
        "Xong, màn hình đã khóa. Khi nào quay lại thì gọi mình nhé.",
        "Mình vừa gửi lệnh khóa máy rồi đó.",
    ],
    "sleep": [
        "Mình cho máy ngủ rồi nha. Bạn cũng nghỉ ngơi chút đi.",
        "Xong, máy đi ngủ rồi. Cần dùng lại thì cứ bảo mình đánh thức.",
        "Mình vừa gửi lệnh cho máy ngủ, mắt bạn cũng được nghỉ luôn.",
    ],
    "play_pause": [
        "Mình bấm phát hoặc dừng nhạc rồi nha.",
        "Xong rồi đó bạn. Muốn đổi lại thì bảo mình bấm thêm lần nữa nhé.",
        "Mình vừa nhấn nút phát nhạc trên máy cho bạn rồi.",
    ],
    "vol_up": [
        "Mình tăng âm lượng lên rồi, bạn nghe rõ hơn chưa?",
        "Xong, loa to hơn một nấc rồi nha.",
        "Mình vặn to lên rồi đó. Chưa đủ thì bảo mình thêm lần nữa.",
    ],
    "vol_down": [
        "Mình giảm âm lượng xuống rồi nha.",
        "Xong, loa nhỏ hơn một nấc rồi. Còn ồn thì mình giảm tiếp.",
        "Mình vặn nhỏ lại rồi đó, dễ chịu hơn chưa bạn?",
    ],
    "mute": [
        "Mình bấm nút tắt tiếng rồi nha. Muốn đổi lại thì bảo mình bấm lần nữa.",
        "Xong, mình vừa nhấn nút mute trên máy.",
        "Mình chuyển trạng thái tắt tiếng của máy rồi đó bạn.",
    ],
}

# --- launch_app ------------------------------------------------------------------------------------------
APPS: dict[str, str] = {
    "antigravity": """
mở Antigravity cho mình với
bật app Antigravity lên đi
cho mình vào Antigravity nha Tomi
khởi động Antigravity giúp mình
mình cần Antigravity, mở lên đi bạn
chạy Antigravity giùm mình
""",
    "antigravity_ide": """
mở Antigravity IDE cho mình code
bật cái IDE của Antigravity lên nha
khởi động Antigravity IDE giùm mình
mình muốn viết code, mở Antigravity IDE đi
vào Antigravity IDE giúp mình nhé
chạy Antigravity IDE lên đi Tomi
cho mình cái IDE Antigravity với
""",
    "terminal": """
mở cửa sổ dòng lệnh cho mình
bật PowerShell lên giùm mình
mở terminal đi bạn
cho mình cái terminal nào
mình cần gõ lệnh, mở terminal nhé
khởi động Windows Terminal giúp mình
mở cái màn hình đen để gõ lệnh đi Tomi
""",
    "explorer": """
mở thư mục máy tính giùm mình
bật File Explorer lên đi
mở trình quản lý file cho mình
mình cần tìm file, mở Explorer nha
cho mình xem các ổ đĩa trong máy đi
mở cửa sổ quản lý thư mục giúp mình
mở This PC lên bạn ơi
cho mình coi trong máy có những thư mục nào
mở folder lên cho mình kiếm tài liệu
mình muốn xem các thư mục trên laptop
mở chỗ chứa file trong máy ra giùm mình
""",
    "browser": """
mở trình duyệt web giúp mình
bật Chrome lên đi Tomi
mở Edge cho mình với
mình muốn lướt web, mở trình duyệt nhé
cho mình cái trình duyệt nào
khởi động trình duyệt giùm mình
mở web lên cho mình tra cứu chút
""",
    "kicad": """
mở KiCad lên vẽ mạch nào
bật phần mềm KiCad giùm mình
mình cần xem lại cái mạch, mở KiCad nha
khởi động KiCad giúp mình
cho mình vào KiCad đi Tomi
mở phần mềm vẽ PCB cho mình
""",
    "zalo": """
mở Zalo cho mình với
bật Zalo trên máy tính lên nha
mình cần nhắn tin, mở Zalo đi
vào Zalo giùm mình bạn ơi
khởi động Zalo PC giúp mình
cho mình cái Zalo lên màn hình đi
""",
    "obs": """
mở OBS lên quay màn hình nào
bật OBS giùm mình
mình sắp livestream, mở OBS giúp nhé
khởi động OBS Studio đi Tomi
mở phần mềm quay màn hình cho mình
cho mình cái OBS đi bạn
mình cần ghi hình màn hình, bật OBS nha
cần quay video hướng dẫn, mở OBS lên nào
""",
}
APP_SPOKEN = {
    "antigravity": "Antigravity", "antigravity_ide": "Antigravity IDE", "terminal": "terminal",
    "explorer": "cửa sổ thư mục", "browser": "trình duyệt", "kicad": "KiCad", "zalo": "Zalo", "obs": "OBS",
}
APP_REPLY = [
    "Mình mở {app} rồi nha.",
    "Xong, {app} đang lên đó bạn.",
    "Mình vừa bật {app} cho bạn, chờ chút xíu là lên màn hình nhé.",
    "{app} đây bạn, làm việc vui nha!",
]

# --- start_claude_remote ---------------------------------------------------------------------------------
CLAUDE: dict[str, str] = {
    "start": """
bật Claude Remote lên cho mình
mở Claude Remote Control đi Tomi
mình muốn điều khiển Claude từ điện thoại, bật remote giúp nhé
khởi động phiên Claude Remote giùm mình
cho Claude Remote chạy đi bạn
kích hoạt điều khiển từ xa của Claude nha
start Claude Remote giúp mình
mình sắp ra ngoài, bật Claude Remote để mình code từ xa
""",
    "status": """
Claude Remote đang chạy không bạn
kiểm tra giúp mình Claude Remote còn bật không
xem Claude Remote Control sao rồi
phiên Claude Remote còn sống không Tomi
Claude Remote bật chưa vậy
coi thử Claude Remote có đang hoạt động không
""",
    "stop": """
tắt Claude Remote đi
dừng phiên Claude Remote giúp mình
ngắt điều khiển từ xa của Claude nha
stop Claude Remote giùm mình
mình về tới nhà rồi, tắt Claude Remote đi bạn
đóng Claude Remote Control lại nhé
không cần Claude Remote nữa, tắt hộ mình
""",
}

# --- pet_control -----------------------------------------------------------------------------------------
PET: dict[str, str] = {
    "feed": """
ăn đi Tomi, mình mời
cho Tomi ăn chút gì nè
rắc cho bạn ít đồ ăn nha
Tomi đói chưa, ăn miếng đi
cho con sứa ăn giùm mình
tới giờ ăn rồi Tomi ơi
mình thưởng cho Tomi một miếng nè
ăn tối thôi Tomi
cho pet ăn đi bạn
tặng bạn ít thức ăn nè, măm đi
""",
    "pet": """
xoa đầu Tomi một cái nè
cưng Tomi ghê, cho mình xoa đầu nha
vuốt ve Tomi chút
Tomi ngoan quá, xoa đầu nào
lại đây mình xoa cho cái
nựng Tomi một cái nè
gãi đầu cho Tomi nha
thương Tomi quá, xoa xoa
""",
    "status": """
Tomi đang đói tới đâu rồi
tình trạng của Tomi giờ sao, kiểm tra xem
xem chỉ số của Tomi giúp mình
Tomi no hay đói vậy, coi thử đi
kiểm tra sức khỏe của Tomi nào
""",
    "mode0": """
chuyển sang hình con sứa đi
cho mình xem con sứa 3D nha
bật chế độ sứa lên giùm mình
đổi màn hình sang sứa phát sáng đi Tomi
quay lại hình sứa giúp mình
hiện con sứa bơi lên lăng kính đi
mình thích con sứa hơn, đổi lại nhé
mode jellyfish đi bạn
""",
    "mode1": """
chuyển sang chế độ lõi AI đi
bật hình HoloCore lên cho mình
đổi qua quả cầu AI nha Tomi
hiện cái lõi AI trên lăng kính giùm mình
cho mình xem hình khối HoloCore đi
màn hình về lại AI HoloCore giúp mình
đổi hologram thành quả cầu nhé
mode HoloCore nha bạn
""",
    "mode2": """
bật nền Matrix lên đi
chuyển sang chế độ Tomi Matrix giúp mình
cho chữ Matrix chạy trên màn hình đi Tomi
đổi qua hiệu ứng Matrix nha
hiện mưa mã xanh kiểu Matrix lên giùm mình
mình muốn xem Tomi với nền Matrix
mode Matrix đi bạn
đổi màn hình sang kiểu hacker Matrix nhé
""",
}
PET_REPLY: dict[str, list[str]] = {
    "feed": [
        "Ngon quá, cảm ơn bạn nha!",
        "Măm măm, đúng lúc mình đang thèm luôn.",
        "Mình ăn rồi nè, bạn cũng nhớ ăn uống đầy đủ nhé.",
    ],
    "feed_stuck": [
        "Ui no căng rồi, bụng mình kẹt luôn nè! Bạn xoa bụng giúp mình với.",
        "Bạn cho ăn nhiều quá mình tròn vo rồi, để mình xì bớt đã nha.",
    ],
    "pet": [
        "Hehe nhột quá, mà thích ghê!",
        "Được bạn xoa đầu là mình có năng lượng cả ngày luôn.",
        "Dễ chịu quá, cảm ơn bạn nha.",
    ],
    "mode0": ["Mình đổi sang con sứa rồi nha, nhìn thư giãn ghê.", "Con sứa 3D lên lăng kính rồi đó bạn."],
    "mode1": ["Mình chuyển sang lõi AI HoloCore rồi nha.", "Quả cầu HoloCore đang quay rồi đó bạn."],
    "mode2": ["Mình bật nền Matrix rồi, nhìn ngầu chưa!", "Chế độ Tomi Matrix lên rồi nha bạn."],
}

# --- get_pc_status ---------------------------------------------------------------------------------------
PC_STATUS = """
máy tính của mình đang chạy những gì vậy
kiểm tra tình trạng PC giúp mình
xem máy tính sao rồi Tomi
Antigravity có đang mở trên máy không
coi giùm mình Tailscale có chạy không
Cloudflared đang bật hay tắt vậy
laptop mình đang mở app nào
kiểm tra xem máy đã cài KiCad chưa
báo cáo trạng thái máy tính cho mình nha
máy mình có cài OBS chưa bạn
"""

# --- ask_antigravity: "utterance | prompt | mode | focus_file" ----------------------------------------------
ASK = """
hỏi Antigravity xem phần firmware làm nhiệm vụ gì | Phần firmware của dự án làm nhiệm vụ gì? | explain |
giải thích giúp mình dự án HoloPet này hoạt động ra sao | Giải thích dự án HoloPet hoạt động ra sao | explain |
đọc file README rồi tóm tắt cho mình | Tóm tắt nội dung README của dự án | explain | README.md
file voice_pipeline.py dùng để làm gì vậy | File voice_pipeline.py dùng để làm gì? | explain | agent-server/voice_pipeline.py
nhờ Antigravity xem hộ thư mục hardware có gì | Thư mục hardware có những gì? | explain |
giải thích file main.cpp trong firmware cho mình hiểu | Giải thích file main.cpp trong firmware | explain | firmware/src/main.cpp
dự án mình có mấy phần chính vậy | Dự án gồm những phần chính nào? | explain |
hỏi Antigravity cách server chọn model AI | Server chọn nhà cung cấp AI theo thứ tự nào? | explain | agent-server/llm_providers.py
xem code phần nhắc việc chạy thế nào giúp mình | Phần nhắc việc trong dự án chạy thế nào? | explain |
soạn cho Antigravity một task sửa lỗi kết nối wifi của firmware | Soạn task sửa lỗi kết nối Wi-Fi trong firmware | task_brief |
viết yêu cầu gửi Antigravity thêm test cho phần bộ nhớ | Thêm test cho phần bộ nhớ dài hạn của agent-server | task_brief |
giao cho Antigravity việc dọn lại giao diện web studio nha | Dọn lại giao diện Web Studio cho gọn và dễ dùng | task_brief |
tạo task cho Antigravity kiểm tra lại chân I2C trên mạch | Kiểm tra lại các chân I2C trên mạch chính | task_brief |
nhờ Antigravity viết hướng dẫn lắp vỏ hộp, soạn yêu cầu giúp mình | Viết hướng dẫn lắp vỏ hộp cho dự án | task_brief |
file config.py có những cài đặt nào vậy Tomi | File config.py có những cài đặt nào? | explain | agent-server/config.py
giải thích phần pet_state.py giúp mình với | Giải thích file pet_state.py | explain | agent-server/pet_state.py
mình quên mất cái mạch của dự án có những khối nào, xem lại giúp | Mạch chính của dự án gồm những khối nào? | explain |
hỏi Antigravity xem web studio đang có những trang gì | Web Studio đang có những trang nào? | explain |
soạn task nhờ Antigravity thêm chế độ hologram mới | Thêm một chế độ hologram mới cho màn hình IPS | task_brief |
đọc file pc_automation.py rồi nói mình biết nó mở app kiểu gì | File pc_automation.py mở ứng dụng bằng cách nào? | explain | agent-server/pc_automation.py
"""
ASK_ANSWERS: dict[str, str] = {
    "Phần firmware của dự án làm nhiệm vụ gì?": "Firmware chạy trên ESP32-S3: vẽ hai màn hình, nghe mic, phát loa và gửi lệnh bàn phím USB tới máy tính.",
    "Giải thích dự án HoloPet hoạt động ra sao": "Khối ESP32-S3 thu giọng nói và gửi về agent-server trên máy tính. Server hiểu câu nói, làm lệnh rồi trả lời lại qua loa và màn hình.",
    "Tóm tắt nội dung README của dự án": "README mô tả bốn phần: agent-server, firmware, hardware và web-studio, kèm cách lắp vỏ và các mục còn chờ thử trên đồ thật.",
    "File voice_pipeline.py dùng để làm gì?": "File này chuyển giọng nói thành chữ, kiểm tra từ gọi Tomi, rồi đọc câu trả lời thành tiếng.",
    "Thư mục hardware có những gì?": "Thư mục hardware chứa mạch in KiCad, mô hình vỏ hộp 12 mặt và bảng mua linh kiện.",
    "Giải thích file main.cpp trong firmware": "File main.cpp khởi động màn hình, mic, loa và Wi-Fi, rồi lặp liên tục để vẽ hình, nghe lệnh và nhận việc từ server.",
    "Dự án gồm những phần chính nào?": "Dự án có bốn phần: agent-server là bộ não, firmware chạy trên ESP32, hardware là mạch và vỏ, web-studio là trang điều khiển.",
    "Server chọn nhà cung cấp AI theo thứ tự nào?": "Server thử lần lượt theo danh sách trong file cài đặt, cái nào lỗi thì chuyển sang cái kế tiếp.",
    "Phần nhắc việc trong dự án chạy thế nào?": "Lời nhắc được lưu vào SQLite cùng thời điểm đến hạn. Đến giờ thì server báo ra màn hình và loa.",
    "Soạn task sửa lỗi kết nối Wi-Fi trong firmware": "Mục tiêu: firmware tự nối lại Wi-Fi khi rớt mạng. Xem firmware/src/main.cpp, thử ngắt router rồi bật lại.",
    "Thêm test cho phần bộ nhớ dài hạn của agent-server": "Mục tiêu: thêm test lưu, sửa và tìm ghi nhớ. Xem agent-server/memory_store.py, chạy pytest để kiểm tra.",
    "Dọn lại giao diện Web Studio cho gọn và dễ dùng": "Mục tiêu: gom các nút theo nhóm, giữ nguyên chức năng. Xem web-studio/index.html và app.js, mở trang kiểm tra lại.",
    "Kiểm tra lại các chân I2C trên mạch chính": "Mục tiêu: đối chiếu chân SDA và SCL giữa mạch và firmware. Xem file KiCad trong hardware/pcb và phần khai báo chân.",
    "Viết hướng dẫn lắp vỏ hộp cho dự án": "Mục tiêu: viết hướng dẫn lắp vỏ theo từng bước có hình. Xem README và hardware/cad, nhờ người mới lắp thử.",
    "File config.py có những cài đặt nào?": "File config.py đọc các cài đặt từ môi trường: nhà cung cấp AI, giọng nói, bảo mật và phần điều khiển máy tính.",
    "Giải thích file pet_state.py": "File này giữ độ đói, độ no và tâm trạng của Tomi, rồi tính lại mỗi khi cho ăn hoặc xoa đầu.",
    "Mạch chính của dự án gồm những khối nào?": "Mạch chính có ESP32-S3, khối nguồn và sạc pin, vòng đèn LED và các đầu nối cho màn hình, mic, loa.",
    "Web Studio đang có những trang nào?": "Web Studio có phần mô phỏng Tomi, trò chuyện, xem mạch, xem vỏ 3D và danh sách linh kiện.",
    "Thêm một chế độ hologram mới cho màn hình IPS": "Mục tiêu: thêm một chế độ hình mới cho lăng kính. Xem phần vẽ màn hình trong firmware và danh sách chế độ ở agent-server.",
    "File pc_automation.py mở ứng dụng bằng cách nào?": "File này chỉ mở các ứng dụng nằm trong danh sách cho phép, tìm đường dẫn rồi khởi chạy và ghi lại nhật ký.",
}

# --- save_memory: "utterance | key | value | category" ------------------------------------------------------
SAVE = """
nhớ giúp mình là mình dị ứng tôm nhé | di_ung | Dị ứng tôm | health
ghi nhớ mình thích trà đào ít đường | do_uong_yeu_thich | Trà đào ít đường | preference
lưu lại là thứ Hai nào mình cũng họp lúc 9 giờ | lich_hop_thu_hai | Họp lúc 9 giờ sáng thứ Hai hằng tuần | schedule
mình hay làm việc buổi tối, bạn nhớ nha | thoi_gian_lam_viec | Hay làm việc buổi tối | habit
nhớ là con mèo nhà mình tên Mực | ten_meo | Con mèo tên Mực | personal
ghi lại giúp mình mã linh kiện mic là INMP441 | ma_mic | Mic dùng loại INMP441 | project
từ giờ nhớ mình không uống cà phê sau 4 giờ chiều nhé | thoi_quen_ca_phe | Không uống cà phê sau 4 giờ chiều | habit
lưu giúp mình pin của dự án là loại 3000 mAh | pin_du_an | Pin 3000 mAh | project
nhớ hộ mình sinh nhật mẹ là 12 tháng 5 | sinh_nhat_me | Sinh nhật mẹ ngày 12 tháng 5 | personal
Tomi ghi nhớ mình thích nhạc lofi khi code | nhac_yeu_thich | Thích nghe nhạc lofi khi code | preference
nhớ giùm vỏ hộp in bằng nhựa PETG | nhua_in_vo | Vỏ hộp in bằng nhựa PETG | project
mình đang học tiếng Nhật, nhớ để nhắc mình nha | dang_hoc | Đang học tiếng Nhật | personal
lưu ý giúp mình là màn hình lăng kính là loại IPS | loai_man_hinh | Màn hình lăng kính là loại IPS | project
nhớ là mình ăn chay ngày rằm | an_chay | Ăn chay vào ngày rằm | habit
ghi nhớ địa chỉ mua linh kiện quen là chợ Nhật Tảo | noi_mua_linh_kien | Hay mua linh kiện ở chợ Nhật Tảo | project
bạn nhớ giúp là mình cận 3 độ nhé | mat | Cận 3 độ | health
nhớ giúp mình deadline bản mẫu là cuối tháng Ba | deadline_ban_mau | Hạn bản mẫu là cuối tháng Ba | project
lưu lại màu đèn mình thích là xanh ngọc | mau_den | Thích đèn màu xanh ngọc | preference
ghi giúp mình số bản vẽ mới nhất là V4 | phien_ban_ban_ve | Bản vẽ mới nhất là V4 | project
mình hay chạy bộ sáng Chủ nhật, nhớ nhé Tomi | chay_bo | Chạy bộ sáng Chủ nhật | habit
nhớ cho mình là máy in 3D cần bàn nhiệt 80 độ | ban_nhiet | Máy in 3D đặt bàn nhiệt 80 độ | project
nhớ kỹ giúp mình: không giao hàng vào thứ Bảy | giao_hang | Không nhận giao hàng vào thứ Bảy | schedule
lưu vào bộ nhớ là mình thích được gọi dậy nhẹ nhàng | cach_danh_thuc | Thích được gọi dậy nhẹ nhàng | preference
ghi nhớ loa của dự án là loại 8 ôm 2 oát | loai_loa | Loa 8 ôm 2 oát | project
nhớ là phòng làm việc của mình ở tầng 2 | phong_lam_viec | Phòng làm việc ở tầng 2 | personal
Tomi ơi nhớ hộ mình thích phim hoạt hình Ghibli | phim_yeu_thich | Thích phim hoạt hình Ghibli | preference
"""
SAVE_REPLY = [
    "Mình ghi nhớ rồi nha.",
    "Mình lưu lại rồi, lúc nào cần bạn cứ hỏi mình.",
    "Nhớ kỹ rồi đó bạn, không quên đâu.",
    "Xong, mình cất vào bộ nhớ rồi nhé.",
]

# --- search_memory: "utterance | query | stored key | stored value | spoken reply"; no key = nothing stored ---
SEARCH = """
mình dị ứng món gì ấy nhỉ | dị ứng | di_ung | Dị ứng tôm | Bạn dị ứng tôm đó, đi ăn nhớ dặn quán nha.
hôm trước mình nói thích uống gì vậy Tomi | thích uống | do_uong_yeu_thich | Trà đào ít đường | Bạn thích trà đào ít đường nè.
con mèo nhà mình tên gì bạn nhớ không | mèo | ten_meo | Con mèo tên Mực | Bé mèo nhà bạn tên Mực, mình nhớ mà.
tìm giúp mình ghi chú về cái mic | mic | ma_mic | Mic dùng loại INMP441 | Bạn ghi là mic dùng loại INMP441 nha.
sinh nhật mẹ mình ngày nào nhỉ | sinh nhật mẹ | sinh_nhat_me | Sinh nhật mẹ ngày 12 tháng 5 | Sinh nhật mẹ bạn là ngày 12 tháng 5 đó, nhớ chuẩn bị quà nha.
mình đã lưu gì về pin của dự án | pin | pin_du_an | Pin 3000 mAh | Bạn lưu là dự án dùng pin 3000 mAh.
vỏ hộp mình định in bằng nhựa gì vậy | nhựa vỏ hộp | nhua_in_vo | Vỏ hộp in bằng nhựa PETG | Bạn định in vỏ bằng nhựa PETG nha.
bạn còn nhớ mình hay nghe nhạc gì khi code không | nhạc khi code | nhac_yeu_thich | Thích nghe nhạc lofi khi code | Nhớ chứ, bạn hay nghe lofi khi code.
hạn làm bản mẫu là khi nào ấy nhỉ | hạn bản mẫu | deadline_ban_mau | Hạn bản mẫu là cuối tháng Ba | Hạn bản mẫu là cuối tháng Ba nha bạn.
xem lại giúp mình màu đèn mình chọn là gì | màu đèn | mau_den | Thích đèn màu xanh ngọc | Bạn chọn màu xanh ngọc đó.
thứ Hai mình họp mấy giờ vậy | họp thứ hai | lich_hop_thu_hai | Họp lúc 9 giờ sáng thứ Hai hằng tuần | Thứ Hai bạn họp lúc 9 giờ sáng nha.
bàn nhiệt máy in 3D mình để bao nhiêu độ nhỉ | bàn nhiệt | ban_nhiet | Máy in 3D đặt bàn nhiệt 80 độ | Bạn đặt bàn nhiệt 80 độ đó.
mình hay mua linh kiện ở đâu ấy | mua linh kiện | noi_mua_linh_kien | Hay mua linh kiện ở chợ Nhật Tảo | Bạn hay mua ở chợ Nhật Tảo nha.
mắt mình cận mấy độ bạn nhớ không | cận | mat | Cận 3 độ | Bạn cận 3 độ, nhớ cho mắt nghỉ thường xuyên nhé.
kiếm trong bộ nhớ xem loa dự án loại nào | loa | loai_loa | Loa 8 ôm 2 oát | Loa của dự án là loại 8 ôm 2 oát nha.
mình từng nói thích phim gì vậy | phim | phim_yeu_thich | Thích phim hoạt hình Ghibli | Bạn thích phim hoạt hình Ghibli đó, cuối tuần xem lại một phim đi.
bạn nhớ biển số xe của mình không | biển số xe | | | Mình chưa thấy bạn lưu biển số xe. Bạn đọc cho mình, mình ghi lại nhé?
tìm xem mình có ghi mật khẩu wifi quán cà phê không | wifi quán cà phê | | | Mình tìm rồi mà chưa có ghi chú nào về wifi quán đó.
size giày của mình là bao nhiêu ấy nhỉ | size giày | | | Mình chưa có ghi chú về size giày của bạn. Bạn nói mình nhớ cho lần sau nha.
mình đã lưu lịch nha sĩ chưa Tomi | nha sĩ | | | Mình chưa thấy lịch nha sĩ nào trong bộ nhớ cả.
xem lại giúp mình mã đơn hàng linh kiện | mã đơn hàng | | | Mình không tìm thấy mã đơn hàng nào bạn đã lưu.
"""

# --- set_reminder: "utterance | title | delay in seconds | spoken delay" --------------------------------------
REMIND = """
10 phút nữa nhắc mình tắt bếp | Tắt bếp | 600 | 10 phút
nhắc mình uống thuốc sau 2 tiếng nha | Uống thuốc | 7200 | 2 tiếng
nửa tiếng nữa gọi mình đi tắm | Đi tắm | 1800 | nửa tiếng
sau 45 phút nhắc mình lấy đồ in 3D ra | Lấy đồ in 3D ra | 2700 | 45 phút
hẹn giờ 5 phút pha trà giúp mình | Trà pha xong | 300 | 5 phút
một tiếng rưỡi nữa nhắc mình gọi cho mẹ | Gọi cho mẹ | 5400 | một tiếng rưỡi
20 phút nữa nhắc mình đứng dậy vận động | Đứng dậy vận động | 1200 | 20 phút
đặt báo thức 25 phút để mình tập trung nhé | Hết 25 phút tập trung | 1500 | 25 phút
lát nữa khoảng 15 phút nhắc mình kiểm tra mạch nha | Kiểm tra mạch | 900 | 15 phút
3 tiếng nữa nhắc mình sạc pin | Sạc pin | 10800 | 3 tiếng
nhắc mình tắt mỏ hàn sau 1 phút | Tắt mỏ hàn | 60 | 1 phút
40 giây nữa báo mình nhấc túi trà ra | Nhấc túi trà ra | 40 | 40 giây
nhắc mình gửi mail cho khách sau 30 phút | Gửi mail cho khách | 1800 | 30 phút
hai tiếng nữa kêu mình đón con nhé | Đón con | 7200 | hai tiếng
đếm ngược 3 phút luộc trứng giùm mình | Trứng luộc xong | 180 | 3 phút
sau một tiếng nhắc mình nghỉ mắt | Nghỉ mắt | 3600 | một tiếng
12 phút nữa nhắc mình rút sạc điện thoại | Rút sạc điện thoại | 720 | 12 phút
nhắc mình họp nhóm sau 50 phút nha Tomi | Họp nhóm | 3000 | 50 phút
90 giây nữa nhắc mình xem lại lò nướng | Xem lại lò nướng | 90 | 90 giây
4 tiếng nữa nhắc mình tưới cây | Tưới cây | 14400 | 4 tiếng
hẹn mình 35 phút nữa phơi đồ | Phơi đồ | 2100 | 35 phút
tiếng rưỡi nữa nhắc mình lưu lại file KiCad | Lưu lại file KiCad | 5400 | tiếng rưỡi
nhắc mình 8 phút nữa vào họp online | Vào họp online | 480 | 8 phút
sau 6 tiếng nhắc mình cho mèo ăn | Cho mèo ăn | 21600 | 6 tiếng
mười lăm phút nữa nhắc mình uống nước | Uống nước | 900 | mười lăm phút
hai mươi phút sau gọi mình dậy nha, mình chợp mắt chút | Dậy thôi | 1200 | hai mươi phút
nhắc mình đổ rác sau 5 phút nữa | Đổ rác | 300 | 5 phút
"""
REMIND_REPLY = [
    "Mình đặt lời nhắc rồi, {delay} nữa mình gọi bạn nha.",
    "Xong, {delay} nữa mình nhắc bạn nhé.",
    "Nhớ rồi nè, đúng {delay} nữa mình báo bạn.",
]

# Durations the first trained model got wrong ("hai tiếng rưỡi" -> 12 minutes): "spoken delay | seconds".
# holdout_cases.py asks for delays that are not in this list, to see whether the model learned the rule.
DURATIONS = """
một phút | 60
hai phút | 120
ba phút | 180
năm phút | 300
bảy phút | 420
chín phút | 540
mười phút | 600
hai phút rưỡi | 150
năm phút rưỡi | 330
một phút rưỡi | 90
hai mươi lăm phút | 1500
ba mươi phút | 1800
bốn mươi phút | 2400
bốn mươi lăm phút | 2700
năm mươi phút | 3000
22 phút | 1320
18 phút | 1080
65 phút | 3900
75 phút | 4500
90 phút | 5400
120 phút | 7200
một tiếng | 3600
hai tiếng | 7200
ba tiếng | 10800
bốn tiếng | 14400
năm tiếng | 18000
sáu tiếng | 21600
bảy tiếng | 25200
chín tiếng | 32400
mười tiếng | 36000
mười hai tiếng | 43200
2 giờ | 7200
5 giờ đồng hồ | 18000
7 tiếng | 25200
9 tiếng | 32400
10 tiếng | 36000
một tiếng rưỡi | 5400
hai tiếng rưỡi | 9000
ba tiếng rưỡi | 12600
năm tiếng rưỡi | 19800
sáu tiếng rưỡi | 23400
1 tiếng rưỡi | 5400
2 tiếng rưỡi | 9000
3 tiếng rưỡi | 12600
1 tiếng 10 phút | 4200
1 tiếng 15 phút | 4500
1 tiếng 30 phút | 5400
1 tiếng 45 phút | 6300
2 tiếng 15 phút | 8100
2 tiếng 30 phút | 9000
3 tiếng 20 phút | 12000
nửa tiếng | 1800
nửa giờ | 1800
mười giây | 10
ba mươi giây | 30
45 giây | 45
"""
DURATION_TASKS = """
đổi pin | Đổi pin
nghỉ tay | Nghỉ tay
uống vitamin | Uống vitamin
đón bé | Đón bé
tắt máy hàn | Tắt máy hàn
gửi báo cáo | Gửi báo cáo
rửa chén | Rửa chén
xem lại mạch | Xem lại mạch
gọi thợ điện | Gọi thợ điện
lấy bánh ra khỏi lò | Lấy bánh ra khỏi lò
"""
DURATION_FORMS = [
    "{d} nữa nhắc mình {t}", "nhắc mình {t} sau {d} nha", "hẹn {d} nữa nhắc mình {t} nhé", "{d} nữa kêu mình {t} nha",
    "sau {d} nhớ nhắc mình {t}", "Tomi ơi {d} nữa báo mình {t} với",
]

# --- several tools in one sentence: "utterance | tool:args JSON ;; tool:args JSON | reply" ----------------------
MULTI = """
bật máy rồi mở KiCad cho mình | pc_hid_action {"cmd": "wake"} ;; launch_app {"app_name": "kicad"} | Mình gọi máy dậy và mở KiCad rồi, vẽ mạch thôi bạn.
mở trình duyệt với Zalo luôn nha | launch_app {"app_name": "browser"} ;; launch_app {"app_name": "zalo"} | Mình mở cả trình duyệt và Zalo rồi đó.
tắt tiếng rồi khóa máy giúp mình | pc_hid_action {"cmd": "mute"} ;; pc_hid_action {"cmd": "lock"} | Mình bấm tắt tiếng và khóa máy rồi nha.
mở Antigravity IDE với terminal cho mình code | launch_app {"app_name": "antigravity_ide"} ;; launch_app {"app_name": "terminal"} | Antigravity IDE và terminal lên rồi, code vui nha.
cho Tomi ăn rồi đổi sang hình con sứa đi | pet_control {"action": "feed", "flakes": 1} ;; pet_control {"action": "set_mode", "mode": 0} | Mình ăn xong rồi và đang bơi thành con sứa nè.
dừng nhạc rồi nhắc mình họp sau 10 phút | pc_hid_action {"cmd": "play_pause"} ;; set_reminder {"title": "Họp", "delay_seconds": 600} | Mình bấm dừng nhạc rồi, 10 phút nữa mình nhắc bạn họp nha.
bật Claude Remote rồi khóa màn hình lại giùm mình | start_claude_remote {"action": "start"} ;; pc_hid_action {"cmd": "lock"} | Claude Remote bật rồi, máy cũng khóa rồi nha.
mở OBS với bật nền Matrix lên quay video nào | launch_app {"app_name": "obs"} ;; pet_control {"action": "set_mode", "mode": 2} | OBS lên rồi, mình cũng bật nền Matrix cho video thêm ngầu.
nhớ mình thích hình quả cầu nhé, rồi đổi sang đó luôn | save_memory {"key": "che_do_yeu_thich", "value": "Thích hình quả cầu AI HoloCore", "category": "preference"} ;; pet_control {"action": "set_mode", "mode": 1} | Mình nhớ rồi và đổi sang quả cầu luôn nè.
tắt Claude Remote rồi cho máy ngủ nha | start_claude_remote {"action": "stop"} ;; pc_hid_action {"cmd": "sleep"} | Mình tắt Claude Remote và cho máy ngủ rồi, bạn nghỉ nhé.
giảm tiếng xuống rồi mở File Explorer giúp mình | pc_hid_action {"cmd": "vol_down"} ;; launch_app {"app_name": "explorer"} | Tiếng nhỏ lại rồi, cửa sổ thư mục cũng mở rồi nha.
kiểm tra máy tính với xem Claude Remote còn chạy không | get_pc_status {} ;; start_claude_remote {"action": "status"} | Máy đang bật bình thường, còn Claude Remote thì hiện không chạy nha.
5 phút nữa nhắc mình tắt bếp, 30 phút nữa nhắc mình đi tắm | set_reminder {"title": "Tắt bếp", "delay_seconds": 300} ;; set_reminder {"title": "Đi tắm", "delay_seconds": 1800} | Mình đặt hai lời nhắc rồi: 5 phút nữa tắt bếp và 30 phút nữa đi tắm.
mở nhạc lên rồi tăng tiếng chút nha | pc_hid_action {"cmd": "play_pause"} ;; pc_hid_action {"cmd": "vol_up"} | Mình bấm phát nhạc và tăng tiếng rồi, quẩy thôi!
giảm âm lượng rồi khóa máy giùm mình | pc_hid_action {"cmd": "vol_down"} ;; pc_hid_action {"cmd": "lock"} | Mình giảm tiếng rồi khóa máy luôn rồi nha.
khóa máy lại rồi tắt tiếng luôn nha | pc_hid_action {"cmd": "lock"} ;; pc_hid_action {"cmd": "mute"} | Mình khóa máy và bấm tắt tiếng rồi đó bạn.
dừng nhạc xong khóa máy cho mình | pc_hid_action {"cmd": "play_pause"} ;; pc_hid_action {"cmd": "lock"} | Mình bấm dừng nhạc và khóa máy rồi, bạn đi đi nha.
dừng nhạc rồi cho máy ngủ đi | pc_hid_action {"cmd": "play_pause"} ;; pc_hid_action {"cmd": "sleep"} | Mình bấm dừng nhạc và cho máy ngủ rồi, bạn nghỉ nha.
gọi máy dậy rồi mở trình duyệt giúp mình | pc_hid_action {"cmd": "wake"} ;; launch_app {"app_name": "browser"} | Máy dậy rồi, trình duyệt cũng lên rồi nha.
mở KiCad rồi giảm tiếng xuống chút nhé | launch_app {"app_name": "kicad"} ;; pc_hid_action {"cmd": "vol_down"} | KiCad lên rồi, tiếng cũng nhỏ lại rồi đó bạn.
khóa màn hình lại, 20 phút nữa nhắc mình vào họp | pc_hid_action {"cmd": "lock"} ;; set_reminder {"title": "Vào họp", "delay_seconds": 1200} | Mình khóa máy rồi, 20 phút nữa mình nhắc bạn vào họp nha.
mở Zalo rồi nhắc mình trả lời khách sau 15 phút | launch_app {"app_name": "zalo"} ;; set_reminder {"title": "Trả lời khách", "delay_seconds": 900} | Zalo lên rồi, 15 phút nữa mình nhắc bạn trả lời khách nha.
hạ âm lượng rồi bật OBS lên giúp mình | pc_hid_action {"cmd": "vol_down"} ;; launch_app {"app_name": "obs"} | Tiếng nhỏ lại rồi, OBS cũng đang lên nha.
"""

# --- tool failed: "utterance | tool args JSON | error returned by the server | honest reply" ---------------------
FAILED = """
mở KiCad giúp mình cái | launch_app {"app_name": "kicad"} | Không tìm thấy file chạy cho 'kicad' trên máy. | Mình không mở được KiCad vì không tìm thấy nó trên máy. Bạn kiểm tra xem đã cài chưa nhé.
bật Zalo lên hộ mình | launch_app {"app_name": "zalo"} | Không tìm thấy file chạy cho 'zalo' trên máy. | Máy mình tìm chưa thấy Zalo bản PC, bạn cài vào rồi mình mở cho nha.
mở OBS đi bạn ơi | launch_app {"app_name": "obs"} | Không tìm thấy file chạy cho 'obs' trên máy. | Mình chưa mở được OBS vì máy chưa có file chạy của nó.
mở trình duyệt đi Tomi | launch_app {"app_name": "browser"} | PC_AUTOMATION_ENABLED=false | Phần điều khiển máy tính đang bị tắt trong cài đặt nên mình chưa mở được trình duyệt.
khởi động Claude Remote đi bạn | start_claude_remote {"action": "start"} | Không tìm thấy `claude` CLI trong PATH. Cài Claude Code CLI hoặc đăng nhập trước khi bật remote-control. | Mình chưa bật được vì máy chưa có Claude Code. Bạn cài và đăng nhập trước rồi gọi mình nha.
chạy Claude Remote Control giúp mình với | start_claude_remote {"action": "start"} | PC_AUTOMATION_ENABLED=false | Phần điều khiển máy tính đang tắt nên mình chưa bật Claude Remote được. Bạn mở lại trong cài đặt giúp mình nhé.
mở terminal lên hộ mình cái | launch_app {"app_name": "terminal"} | Lỗi mở terminal: [WinError 5] Access is denied | Windows không cho mình mở terminal lần này. Bạn thử mở tay xem có báo gì không nha.
tắt phiên Claude Remote đi Tomi | start_claude_remote {"action": "stop"} | Không dừng được Claude Remote Control | Mình thử tắt mà Claude Remote chưa chịu dừng. Bạn đóng nó trực tiếp trên máy giúp mình nhé.
"""

# --- "Tomi's own fast replies are in the history": previous turn, then a new command that still needs a real call --
AFTER_FAST_REPLY = """
khóa máy đi | Tomi: Đã gửi lệnh Win+L khóa máy. | mình quay lại rồi, bật máy lên nha | pc_hid_action {"cmd": "wake"} | Chào bạn quay lại! Mình gọi máy dậy rồi nha.
tăng âm lượng | Tomi: Đã thực thi lệnh PC 'vol_up'. | thêm chút nữa đi | pc_hid_action {"cmd": "vol_up"} | Mình tăng thêm một nấc nữa rồi nha.
giảm âm lượng | Tomi: Đã thực thi lệnh PC 'vol_down'. | vẫn còn to, bớt nữa giùm mình | pc_hid_action {"cmd": "vol_down"} | Mình giảm thêm rồi, bạn nghe thử xem vừa chưa.
mở terminal | Tomi: Đã mở terminal (PID 8124). | giờ mở thêm trình duyệt nữa | launch_app {"app_name": "browser"} | Trình duyệt lên rồi nha bạn.
đổi sang chế độ sứa 3D | Tomi: Đã chuyển màn hình sang 3D Jellyfish. | thôi quay lại quả cầu đi | pet_control {"action": "set_mode", "mode": 1} | Mình đổi lại quả cầu HoloCore rồi nha.
bật Claude Remote Control | Tomi: Đã bật claude remote-control. | xong việc rồi, tắt nó đi | start_claude_remote {"action": "stop"} | Mình tắt Claude Remote rồi nha.
cho Tomi ăn | Tomi: *chomp* Đã cái nư! Cá cảm ơn nha!. | ăn thêm miếng nữa nè | pet_control {"action": "feed", "flakes": 1} | Thêm miếng nữa luôn, ngon quá bạn ơi!
nhắc tôi sau 10 phút uống nước | Tomi: Đã đặt nhắc việc: 'uống nước'. | nhắc thêm sau 20 phút đi bộ nữa nha | set_reminder {"title": "Đi bộ", "delay_seconds": 1200} | Mình đặt thêm rồi, 20 phút nữa nhắc bạn đi bộ nhé.
phát nhạc | Tomi: Đã thực thi lệnh PC 'play_pause'. | dừng lại đi, ồn quá | pc_hid_action {"cmd": "play_pause"} | Mình bấm dừng rồi nha, yên tĩnh lại rồi.
mở KiCad | Tomi: Đã mở kicad (PID 9032). | mở luôn thư mục chứa file cho mình | launch_app {"app_name": "explorer"} | Cửa sổ thư mục mở rồi đó bạn.
tắt tiếng | Tomi: Đã thực thi lệnh PC 'mute'. | họp xong rồi, bật tiếng lại nha | pc_hid_action {"cmd": "mute"} | Mình bấm lại nút tắt tiếng rồi, máy có tiếng lại nha.
nhớ giúp mình thích trà đào | Tomi: Mình đã ghi nhớ thông tin này vào SQLite rồi nhé. | nhớ thêm là ít đá nữa | save_memory {"key": "do_uong_yeu_thich", "value": "Trà đào ít đá", "category": "preference"} | Mình nhớ rồi, trà đào ít đá nha.
bật nền Matrix | Tomi: Đã chuyển màn hình sang Tomi Matrix. | đẹp đó, giờ đổi qua con sứa coi | pet_control {"action": "set_mode", "mode": 0} | Con sứa bơi ra rồi nè bạn.
mở Antigravity | Tomi: Đã mở antigravity (PID 7710). | mình cần bản IDE cơ | launch_app {"app_name": "antigravity_ide"} | Mình mở Antigravity IDE rồi nha.
"""
