/*
 * 그림 얼굴 스킨. 설명은 picture.h.
 *
 * SPDX-License-Identifier: MIT
 */
#include "picture.h"
#if CONFIG_STACKCHAN_AVATAR_SKIN_PICTURE
#if __has_include("assets/picture_assets.h")
#include "assets/picture_assets.h"
#else
#include "legacy_assets.h"  // 선택: 다른 심볼 이름으로 만든 조각을 잇는 헤더(공개 샘플 빌드에서는 쓰이지 않는다)
#endif

using namespace uitk;
using namespace uitk::lvgl_cpp;
using namespace stackchan::avatar;

/* 깜빡임 동작은 눈 값을 25로 내렸다가 되돌린다. 이 값 이하면 감은 눈 조각을 쓴다. */
static const int _eyes_closed_below = 30;
/* 가만히 있을 때 표정 동작은 눈 위치를 -20~20 사이에서 움직인다. 이만큼 벗어나면 곁눈 조각을 쓴다. */
static const int _gaze_side_from = 10;
/* 말할 때 동작은 입 값을 다물 때 0~20, 벌릴 때 40~80으로 번갈아 준다. */
static const int _mouth_half_from = 12;
static const int _mouth_o_from    = 50;

static lv_obj_t* make_piece(lv_obj_t* parent, const lv_image_dsc_t* src, int x, int y)
{
    lv_obj_t* img = lv_image_create(parent);
    lv_image_set_src(img, src);
    lv_obj_set_pos(img, x, y);
    return img;
}

/* 얼굴 8세트: 감정마다 눈·깜빡임·다문 입·말하는 입이 한 방향이어야 한다(슬픈 눈인데 깜빡일 때 웃는 눈,
 * 말할 때 웃는 입이 섞여 어색했다). 화난 얼굴은 빼고 생각 얼굴로 대신한다. */
static bool smiling_eyes(Emotion e)
{
    return e == Emotion::Happy || e == Emotion::Laughing;
}

void PictureFace::refreshEyes()
{
    const lv_image_dsc_t* next = &picture_eyes_open;

    if (emotion == Emotion::Sleepy) {
        next = &picture_eyes_sleepy;
    } else if (smiling_eyes(emotion)) {
        next = &picture_eyes_happy;  // 웃으며 감은 눈이라 깜빡임과 겹쳐도 그대로 둔다
    } else if (!eyes_visible || eye_weight <= _eyes_closed_below) {
        next = &picture_eyes_sleepy;  // 깜빡임: 웃지 않는 처진 감은 눈(웃는 감은 눈은 기쁨 계열에만)
    } else if (emotion == Emotion::Sad) {
        next = &picture_eyes_sad;
    } else if (emotion == Emotion::Doubt || emotion == Emotion::Angry) {
        next = &picture_eyes_doubt;
    } else if (emotion == Emotion::Embarrassed) {
        next = &picture_eyes_embarrassed;
    } else if (emotion == Emotion::Surprised) {
        next = &picture_eyes_surprised;
    } else if (gaze_x <= -_gaze_side_from) {
        next = &picture_eyes_left;
    } else if (gaze_x >= _gaze_side_from) {
        next = &picture_eyes_right;
    }

    if (eyes && next != _cur_eyes) {
        _cur_eyes = next;
        lv_image_set_src(eyes, next);
    }
}

void PictureFace::refreshMouth()
{
    /* 감정별 [다문 입, 작게 말하기, 크게 말하기]. 말할 때 입 값 12 이상이면 작게, 50 이상이면 크게. */
    const lv_image_dsc_t* closed = &picture_mouth_closed;
    const lv_image_dsc_t* small  = &picture_mouth_half;
    const lv_image_dsc_t* big    = &picture_mouth_o;
    switch (emotion) {
        case Emotion::Happy:
            big = &picture_mouth_e;
            break;
        case Emotion::Laughing:
            closed = &picture_mouth_happy;
            small  = &picture_mouth_e;
            big    = &picture_mouth_open;
            break;
        case Emotion::Embarrassed:
            closed = &picture_mouth_embarrassed;
            small  = &picture_mouth_sleepy;
            break;
        case Emotion::Sad:
            closed = &picture_mouth_sad;
            small  = &picture_mouth_sleepy;
            break;
        case Emotion::Doubt:
        case Emotion::Angry:
            closed = &picture_mouth_doubt;
            small  = &picture_mouth_sleepy;
            break;
        case Emotion::Surprised:
            closed = &picture_mouth_surprised;
            small  = &picture_mouth_surprised;
            break;
        case Emotion::Sleepy:
            closed = &picture_mouth_sleepy;
            small  = &picture_mouth_sleepy;
            break;
        default:
            break;
    }

    const lv_image_dsc_t* next = closed;
    if (mouth_weight >= _mouth_o_from) {
        next = big;
    } else if (mouth_weight >= _mouth_half_from) {
        next = small;
    }

    if (mouth && next != _cur_mouth) {
        _cur_mouth = next;
        lv_image_set_src(mouth, next);
    }
}

void PictureAvatar::init(lv_obj_t* parent, const lv_font_t* font)
{
    _pannel = std::make_unique<Container>(parent);
    _pannel->align(LV_ALIGN_CENTER, 0, 0);
    _pannel->setSize(320, 240);
    _pannel->setRadius(0);
    _pannel->setBorderWidth(0);
    _pannel->setPadding(0, 0, 0, 0);
    _pannel->setBgColor(secondaryColor);
    _pannel->removeFlag(LV_OBJ_FLAG_SCROLLABLE);

    // 그림 객체는 눌림을 받지 않으므로 화면을 누르면 판이 받는다(공식 동작: 눌러서 대화 시작)
    make_piece(_pannel->get(), &picture_base, 0, 0);

    _face        = std::make_shared<PictureFace>();
    _face->eyes  = make_piece(_pannel->get(), &picture_eyes_open, PICTURE_EYES_X, PICTURE_EYES_Y);
    _face->mouth = make_piece(_pannel->get(), &picture_mouth_closed, PICTURE_MOUTH_X, PICTURE_MOUTH_Y);
    _face->refreshEyes();
    _face->refreshMouth();

    _key_elements.leftEye  = std::make_unique<PictureEyes>(_face, true);
    _key_elements.rightEye = std::make_unique<PictureEyes>(_face, false);
    _key_elements.mouth    = std::make_unique<PictureMouth>(_face);
    _key_elements.speechBubble =
        std::make_unique<DefaultSpeechBubble>(_pannel->get(), primaryColor, secondaryColor, font);
}

PictureAvatar::~PictureAvatar()
{
    // 부품을 먼저 지우고 판을 지운다(판이 지워지면 그 안의 그림 객체도 함께 지워진다)
    _key_elements.speechBubble.reset();
    _key_elements.mouth.reset();
    _key_elements.rightEye.reset();
    _key_elements.leftEye.reset();
    if (_face) {
        _face->eyes  = nullptr;
        _face->mouth = nullptr;
    }
    _pannel.reset();
}

Container* PictureAvatar::getPanel() const
{
    return _pannel ? _pannel.get() : nullptr;
}

PictureEyes::PictureEyes(std::shared_ptr<PictureFace> face, bool drives) : _face(std::move(face)), _drives(drives)
{
    _weight = 100;
}

void PictureEyes::setPosition(const Vector2i& position)
{
    Element::setPosition(position);
    if (_drives) {
        _face->gaze_x = _position.x;
        _face->refreshEyes();
    }
}

void PictureEyes::setWeight(int weight)
{
    Feature::setWeight(weight);
    if (_drives) {
        _face->eye_weight = _weight;
        _face->refreshEyes();
    }
}

void PictureEyes::setEmotion(const Emotion& emotion)
{
    if (getIgnoreEmotion()) {
        return;
    }
    // 표정마다 눈 조각이 따로 있으므로 열림 정도는 늘 '뜬 눈'으로 돌려 둔다(깜빡임이 이 값을 기준으로 삼는다)
    Feature::setWeight(100);
    if (_drives) {
        _face->emotion    = emotion;
        _face->eye_weight = _weight;
        _face->refreshEyes();
    }
}

void PictureEyes::setVisible(bool visible)
{
    Element::setVisible(visible);
    if (_drives) {
        // 흔들릴 때 공식 동작이 눈을 숨기고 그 자리에 어지러움 표시를 그린다. 그림 얼굴은 눈을 감긴다.
        _face->eyes_visible = visible;
        _face->refreshEyes();
    }
}

PictureMouth::PictureMouth(std::shared_ptr<PictureFace> face) : _face(std::move(face))
{
}

void PictureMouth::setWeight(int weight)
{
    Feature::setWeight(weight);
    _face->mouth_weight = _weight;
    _face->refreshMouth();
}

void PictureMouth::setEmotion(const Emotion& emotion)
{
    if (getIgnoreEmotion()) {
        return;
    }
    _face->emotion = emotion;
    _face->refreshMouth();
}

#endif  // CONFIG_STACKCHAN_AVATAR_SKIN_PICTURE
