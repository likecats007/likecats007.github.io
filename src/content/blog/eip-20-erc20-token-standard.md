---
title: "EIP-20(ERC-20): 이더리움 토큰이 같은 방식으로 동작하게 하는 표준"
description: "ERC-20이 등장한 이유와 transfer, approve, transferFrom의 역할, 실제 USDC·Uniswap 사용 흐름과 승인 시 주의점을 정리한다."
pubDate: 2026-12-03T13:08
category: 블로그/기술문서
tags: [Ethereum, EIP-20, ERC-20, 스마트컨트랙트]
draft: false
---

이더리움 지갑에 토큰을 추가하거나 탈중앙화 거래소에서 스왑할 때, 서로 다른 토큰이 비슷한 방식으로 조회되고 전송되는 것을 볼 수 있다. 이 공통 동작을 가능하게 하는 대표 표준이 ERC-20이다. 이 글에서는 EIP-20이 해결하려 한 문제와 핵심 함수를 살펴보고, 이더리움 메인넷에서 사용되는 사례를 연결해 본다.

## 용어 정리

| 용어 | 설명 |
| --- | --- |
| **EIP와 ERC** | EIP는 이더리움의 변경이나 표준을 제안하고 기록하는 문서다. ERC는 그중 애플리케이션이 구현할 수 있는 인터페이스·규약을 다루는 표준 분류다. EIP-20 문서는 최종적으로 ERC-20 토큰 표준으로 널리 불린다. |
| **스마트 컨트랙트** | 이더리움 가상 머신(EVM)에서 실행되는 프로그램이다. 주소를 가지며, 함수 호출과 트랜잭션에 따라 토큰 잔액 같은 상태를 바꿀 수 있다. |
| **토큰 컨트랙트** | 토큰의 잔액과 전송 규칙을 기록하는 스마트 컨트랙트다. ERC-20은 이 컨트랙트가 외부에 제공해야 할 공통 함수와 이벤트를 정의한다. |
| **대체 가능성(Fungibility)** | 같은 종류의 단위끼리 서로 바꾸어도 구별할 필요가 없는 성질이다. ERC-20 토큰은 기본적으로 개별 단위보다 주소별 총수량을 다룬다. |
| **주소(Address)** | 계정 또는 컨트랙트를 식별하는 20바이트 값이다. 토큰 전송에서는 보내는 주소, 받는 주소, 위임받는 컨트랙트 주소를 구분하는 데 사용한다. |
| **잔액(Balance)** | 한 주소가 보유한 토큰 수량이다. `balanceOf`는 토큰 컨트랙트가 기록한 특정 주소의 잔액을 조회한다. |
| **승인량(Allowance)** | 소유자가 다른 주소에 대신 사용하도록 허용한 최대 수량이다. `approve`로 설정하고 `allowance`로 확인하며, `transferFrom`은 이 권한을 사용해 토큰을 옮긴다. |
| **Spender(사용 대리인)** | 승인량을 받아 소유자 대신 `transferFrom`을 호출할 수 있는 주소다. 보통 거래소 라우터나 디앱 컨트랙트가 이 역할을 하므로 지갑에서 대상 주소를 확인해야 한다. |
| **이벤트(Event)와 인덱서(Indexer)** | 이벤트는 컨트랙트가 트랜잭션 실행 중 남기는 로그다. 인덱서는 이 로그를 모아 지갑이나 블록 탐색기가 전송 기록을 빠르게 검색할 수 있도록 정리하는 서비스다. |
| **Decimals(소수 자릿수)** | 컨트랙트가 정수로 저장한 토큰 수량을 화면에 표시할 때 소수점 위치를 정하는 선택 정보다. 예를 들어 decimals가 6이면 내부 정수 1,000,000을 사용자 화면에서 1토큰으로 표현한다. 이 값은 토큰마다 다르고 모든 컨트랙트가 반드시 제공하는 것은 아니다. |
| **DEX와 스왑** | DEX는 중앙 운영자 대신 스마트 컨트랙트로 토큰을 교환하는 탈중앙화 거래소다. 스왑은 한 토큰을 다른 토큰으로 바꾸는 작업이며, 라우터가 사용자의 ERC-20 토큰을 `transferFrom`으로 가져올 수 있다. |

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
