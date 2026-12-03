---
title: "EIP-20(ERC-20): 이더리움 토큰이 같은 방식으로 동작하게 하는 표준"
description: "ERC-20이 등장한 이유와 transfer, approve, transferFrom의 역할, 실제 USDC·Uniswap 사용 흐름과 승인 시 주의점을 정리한다."
pubDate: 2026-12-03T13:08
category: 블로그/기술문서
tags: [Ethereum, EIP-20, ERC-20, 스마트컨트랙트]
draft: false
---

## 들어가며

이더리움 지갑에 토큰을 추가하거나 탈중앙화 거래소에서 스왑할 때, 서로 다른 토큰이 비슷한 방식으로 조회되고 전송되는 것을 볼 수 있다. 이 공통 동작을 가능하게 하는 대표 표준이 ERC-20이다. 이 글에서는 EIP-20이 해결하려 한 문제와 핵심 함수를 살펴보고, 이더리움 메인넷에서 사용되는 사례를 연결해 본다.

## 왜 EIP-20이 나왔나

토큰마다 잔액 조회와 전송 함수가 제각각이면 지갑, 거래소, 디앱은 토큰별 통합 코드를 따로 만들어야 한다. 토큰을 새로 추가할 때마다 앱을 수정해야 하므로 생태계가 커질수록 호환성 비용도 늘어난다.

EIP-20은 토큰 컨트랙트가 공통 함수와 이벤트를 제공하게 해, 다른 애플리케이션이 토큰의 구현 세부사항을 몰라도 같은 인터페이스로 다루도록 제안했다. 이 문서는 현재 **ERC-20 Token Standard**로 불리는 최종 ERC 표준이다. [EIP-20 공식 명세](https://eips.ethereum.org/EIPS/eip-20)

## 핵심 인터페이스

- `balanceOf(account)`: 주소의 토큰 잔액을 조회한다.
- `transfer(to, amount)`: 호출자가 자신의 토큰을 직접 전송한다.
- `approve(spender, amount)`: 다른 주소나 컨트랙트가 대신 사용할 수 있는 수량을 설정한다.
- `allowance(owner, spender)`: 위임된 사용 한도를 조회한다.
- `transferFrom(from, to, amount)`: 승인받은 주소가 소유자의 토큰을 가져와 전송한다.
- `Transfer`, `Approval` 이벤트: 토큰 이동과 승인 변경을 지갑·인덱서가 추적할 수 있게 한다.

여기서 `approve`와 `transferFrom`의 조합이 중요하다. 예를 들어 사용자가 토큰을 보유하고 있고 거래소 컨트랙트가 스왑을 수행한다면, 사용자는 먼저 거래소에 일정 한도를 승인한다. 이후 거래소는 그 한도 안에서 `transferFrom`을 호출해 스왑에 필요한 토큰을 가져온다.

`name`, `symbol`, `decimals`는 토큰을 표시하는 데 유용하지만 선택 항목이다. 따라서 클라이언트는 이 메서드가 항상 있다고 가정하면 안 된다. 또 표준은 `transfer`와 `transferFrom`의 반환값이 `false`일 수 있으므로 호출자가 성공 여부를 확인하도록 요구한다. 반환값을 무시하면 실패한 토큰 이동을 성공한 것으로 취급할 수 있다.

## 실제 사용 사례: USDC와 Uniswap V2

Circle은 이더리움에서 발행하는 USDC를 ERC-20 토큰으로 제공한다. Uniswap V2 Router02의 유동성 공급 흐름에서는 사용자가 ERC-20 토큰을 라우터에 승인하고, 라우터가 `transferFrom`으로 토큰을 페어 컨트랙트에 전달한다. 즉, 표준 함수는 지갑의 송금 버튼에만 쓰이는 것이 아니라 여러 컨트랙트가 자산을 조합하는 기반이 된다. [Circle USDC on Ethereum](https://www.circle.com/multi-chain-usdc/ethereum), [Uniswap V2 메인넷 배포 주소](https://developers.uniswap.org/docs/protocols/v2/deployments), [Uniswap V2 Router02 소스](https://github.com/Uniswap/v2-periphery/blob/master/contracts/UniswapV2Router02.sol)

## 승인 기능을 사용할 때의 보안 주의점

ERC-20 승인은 사용 편의를 높이지만, 승인받은 주소는 설정한 한도까지 사용자의 토큰을 가져갈 수 있다. 지갑에서 승인 요청이 나오면 토큰 이름만 보지 말고 **승인 대상 주소와 한도**를 확인해야 한다. 사용하지 않는 오래된 승인은 지갑이나 신뢰할 수 있는 도구에서 취소할 수 있다.

`approve`는 기존 허용량을 새로운 값으로 덮어쓴다. 표준은 허용량을 변경할 때 기존 한도를 0으로 만든 뒤 새 한도를 설정하도록 사용자 인터페이스에 권고한다. 이는 기존 승인과 새 승인이 거래 순서에 따라 모두 사용될 수 있는 경쟁 조건을 줄이기 위한 주의점이다. [EIP-20 approve 주의사항](https://eips.ethereum.org/EIPS/eip-20#approve)

또한 ERC-20 준수는 모든 토큰의 경제 정책이나 관리자 권한이 같다는 뜻이 아니다. 토큰마다 발행량 변경, 계정 동결, 업그레이드, 전송 수수료 기능이 다를 수 있다. 실제로 사용할 때는 인터페이스뿐 아니라 컨트랙트의 권한과 동작도 확인해야 한다.

## 정리

ERC-20의 가장 큰 가치는 토큰의 가치를 정하는 데 있지 않고, 서로 다른 토큰과 앱 사이의 **공통 언어**를 제공하는 데 있다. `approve`와 `transferFrom`은 디앱이 사용자 자산을 대신 다루게 해 주지만, 그만큼 승인 권한의 범위도 중요해진다. 함수 이름을 익히는 것과 함께 승인 한도를 점검하는 습관까지 가져가야 이 표준을 안전하게 사용할 수 있다.

## 참고 자료

- [EIP-20: Token Standard](https://eips.ethereum.org/EIPS/eip-20)
- [Circle: USDC on Ethereum](https://www.circle.com/multi-chain-usdc/ethereum)
- [Uniswap V2 deployments](https://developers.uniswap.org/docs/protocols/v2/deployments)
- [Uniswap V2 Router02 source code](https://github.com/Uniswap/v2-periphery/blob/master/contracts/UniswapV2Router02.sol)
