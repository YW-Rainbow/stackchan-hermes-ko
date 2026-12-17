/*
 * 그림 얼굴 스킨 (공식 StackChan 펌웨어의 얼굴 틀에 얹는 층)
 *
 * 공식 얼굴은 왼눈·오른눈·입 부품의 값(열림 정도, 위치, 표정)을 바꿔 도형으로 그린다.
 * 이 스킨은 같은 값을 받아 미리 만든 그림 조각을 고른다: 바탕 1장 위에 눈 조각, 입 조각.
 * 공식 동작(깜빡임, 말할 때 입, 쓰다듬기, 흔들림, 가만히 있을 때 표정)은 고치지 않고 그대로 쓴다.
 *
 * 그림 조각은 assets/picture_assets.{c,h} 에 둔다. 공개 샘플은 faces/sample/make_skin.mjs 가 만든다.
 * picture_assets.h 가 없으면 legacy_assets.h(선택, 따로 둘 때만)로 다른 이름의 조각을 잇는다.
 *
 * SPDX-License-Identifier: MIT
 */
#pragma once
#include "sdkconfig.h"
#if CONFIG_STACKCHAN_AVATAR_SKIN_PICTURE
#include "../../avatar/avatar.h"
#include "../../avatar/elements/feature.h"
#include "../default/default.h"
#include <lvgl.h>
#include <smooth_lvgl.hpp>
#include <memory>

namespace stackchan::avatar {

/* 눈·입 부품이 함께 보는 얼굴 상태. 그림 객체는 바탕 판의 자식이라 판이 지워질 때 같이 지워진다. */
struct PictureFace {
    lv_obj_t* eyes  = nullptr;
    lv_obj_t* mouth = nullptr;

    Emotion emotion   = Emotion::Neutral;
    int eye_weight    = 100;  // 100 = 뜬 눈. 깜빡임은 25까지 내린다
    int gaze_x        = 0;    // -100(화면 왼쪽) ~ 100
    bool eyes_visible = true;
    int mouth_weight  = 0;  // 0 = 다문 입, 클수록 크게 벌림

    void refreshEyes();
    void refreshMouth();

private:
    const lv_image_dsc_t* _cur_eyes  = nullptr;
    const lv_image_dsc_t* _cur_mouth = nullptr;
};

class PictureAvatar : public Avatar {
public:
    // DefaultAvatar와 같은 이름을 둔다(말풍선 색으로만 쓴다)
    lv_color_t primaryColor   = lv_color_white();
    lv_color_t secondaryColor = lv_color_black();

    ~PictureAvatar();

    void init(lv_obj_t* parent, const lv_font_t* font = &lv_font_montserrat_16);
    uitk::lvgl_cpp::Container* getPanel() const;

private:
    std::unique_ptr<uitk::lvgl_cpp::Container> _pannel;
    std::shared_ptr<PictureFace> _face;
};

/* 두 눈은 그림 조각 하나에 함께 들어 있다. 왼눈 부품이 그림을 바꾸고, 오른눈 부품은 값만 받아 둔다. */
class PictureEyes : public Feature {
public:
    PictureEyes(std::shared_ptr<PictureFace> face, bool drives);

    void setPosition(const uitk::Vector2i& position) override;
    void setWeight(int weight) override;
    void setEmotion(const Emotion& emotion) override;
    void setVisible(bool visible) override;

private:
    std::shared_ptr<PictureFace> _face;
    bool _drives = false;
};

class PictureMouth : public Feature {
public:
    explicit PictureMouth(std::shared_ptr<PictureFace> face);

    void setWeight(int weight) override;
    void setEmotion(const Emotion& emotion) override;

private:
    std::shared_ptr<PictureFace> _face;
};

}  // namespace stackchan::avatar
#endif  // CONFIG_STACKCHAN_AVATAR_SKIN_PICTURE
