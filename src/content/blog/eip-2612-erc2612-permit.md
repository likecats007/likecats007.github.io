---
title: "EIP-2612(ERC-2612): 서명으로 처리하는 ERC-20 토큰 승인"
description: "permit이 approve의 두 트랜잭션 흐름을 어떻게 줄이는지, EIP-712 서명과 Uniswap V2 사용 사례, 피싱·재사용 위험을 정리한다."
pubDate: 2026-12-03T13:08
category: 블로그/기술문서
tags: [Ethereum, EIP-2612, ERC-2612, EIP-712, 스마트컨트랙트]
draft: false
---

ERC-20 토큰을 디앱에 처음 사용할 때 `approve` 트랜잭션을 보내고, 이어서 스왑이나 예치 트랜잭션을 보내는 경우가 많다. 두 작업 각각에 온체인 트랜잭션과 가스가 필요하다. EIP-2612는 토큰 소유자가 서명으로 사용 승인을 만들 수 있도록 `permit` 기능을 확장해 이 흐름을 개선한다.

## 용어 정리

| 용어 | 설명 |
| --- | --- |
| **ERC-20** | 대체 가능한 토큰의 잔액·전송·승인 인터페이스를 정의한 이더리움 표준이다. EIP-2612는 이 표준을 대체하지 않고 서명으로 allowance를 설정하는 선택 기능을 덧붙인다. |
| **Allowance(승인량)** | 토큰 소유자가 특정 주소에 대신 사용하도록 허용한 최대 토큰 수량이다. `approve`로 온체인에서 설정하거나, ERC-2612 `permit` 서명으로 설정할 수 있다. |
| **Spender(사용 대리인)** | allowance를 받은 디앱 컨트랙트나 주소다. 이 주소는 허용량 범위 안에서 `transferFrom`을 실행할 수 있으므로, 서명 요청에 표시된 대상과 일치하는지 확인해야 한다. |
| **`approve`와 `transferFrom`** | `approve`는 토큰 컨트랙트의 allowance를 직접 변경하는 트랜잭션이다. `transferFrom`은 승인받은 spender가 그 권한을 사용해 토큰을 이동하는 함수다. 일반 흐름에서는 이 두 동작이 서로 다른 트랜잭션이 될 수 있다. |
| **Permit(허가 서명)** | 토큰 소유자가 spender와 수량을 승인한다는 내용을 개인키로 서명한 데이터다. 서명은 그 자체로 상태를 변경하지 않으며, 누군가 이를 컨트랙트의 `permit` 함수에 제출해야 allowance가 기록된다. |
| **EIP-712 Typed Data** | 서명할 내용을 필드 이름과 자료형이 있는 구조화된 데이터로 표현하는 방식이다. 지갑은 일반 해시 서명보다 owner, spender, value 같은 항목을 읽기 쉬운 형태로 보여줄 수 있다. |
| **도메인 구분자(Domain Separator)** | 서명 데이터가 어느 컨트랙트와 체인에서 쓰이는지 구분하는 EIP-712 정보다. 컨트랙트와 체인 맥락을 올바르게 포함하면 다른 토큰이나 체인에서 같은 서명이 재사용되는 위험을 줄인다. |
| **Nonce와 재생 공격(Replay Attack)** | nonce는 소유자별 서명 사용 번호다. `permit`이 성공하면 증가하므로 같은 서명을 반복 제출해 다시 승인시키기 어렵다. 다른 도메인에서 서명을 재사용하는 공격은 도메인 구분자가 막도록 설계한다. |
| **Deadline(만료 시각)** | permit 서명을 제출할 수 있는 마지막 블록 시각이다. 기한이 지나면 컨트랙트는 서명을 거절한다. 짧은 유효기간은 서명 보유자가 나중에 임의 시점에 제출할 수 있는 시간을 줄인다. |
| **릴레이어(Relayer)** | 사용자가 만든 서명을 받아 대신 온체인 트랜잭션으로 제출하는 서비스나 주체다. 릴레이어는 제출을 대행할 수 있지만 트랜잭션 가스는 누군가 부담해야 한다. |
| **Gasless(가스리스) UX** | 사용자 화면에서 ETH를 직접 내지 않고 작업하는 경험을 가리키는 말이다. 네트워크에서 가스가 사라지는 것은 아니다. 릴레이어, 디앱 또는 다른 주체가 트랜잭션 비용을 대신 지불한다. |

## 왜 permit이 필요했나

기본 ERC-20의 `approve`는 호출한 주소(`msg.sender`)가 자신의 allowance를 변경한다. 사용자가 디앱과 상호작용하려면 승인 트랜잭션을 먼저 보내야 하고, 그 다음 실제 기능 실행 트랜잭션을 보내야 할 수 있다. 토큰 승인만 할 때에도 사용자는 가스용 ETH를 보유해야 한다.

EIP-2612는 EIP-20에 `permit`을 추가한다. 이 함수는 `msg.sender`를 이용한 직접 승인 대신, 사용자가 만든 서명으로 `allowance[owner][spender]`를 변경한다. 서명 데이터는 EIP-712의 typed structured data 형식을 따른다. [EIP-2612 명세](https://eips.ethereum.org/EIPS/eip-2612), [EIP-712 명세](https://eips.ethereum.org/EIPS/eip-712)

## permit이 동작하는 방식

서명에는 보통 다음 항목이 묶인다.

- `owner`: 토큰 소유자
- `spender`: 토큰을 사용할 주소
- `value`: 허용할 수량
- `nonce`: 해당 소유자의 순차 사용 번호
- `deadline`: 서명이 유효한 마지막 시각

누군가 `permit` 함수를 호출하면 컨트랙트가 서명을 검증하고 allowance를 설정한 뒤 nonce를 증가시킨다. nonce는 같은 서명이 다시 쓰이는 것을 막는다. EIP-712 도메인 구분자는 서명을 해당 컨트랙트와 체인에 묶어 다른 도메인에서의 재사용 위험을 줄이도록 설계된다.

서명만으로 블록체인 상태가 바뀌는 것은 아니다. 누군가 그 서명을 포함한 트랜잭션을 제출해야 하며, 트랜잭션에는 여전히 가스가 든다. 다만 디앱이나 릴레이어가 `permit`과 실제 작업을 한 트랜잭션으로 묶으면 사용자는 승인 전용 트랜잭션을 따로 보내지 않을 수 있다. 사용자가 가스를 직접 내지 않는 경우에는 릴레이어 등 다른 주체가 비용을 부담한다.

## 실제 사용 사례: Uniswap V2 LP 토큰

Uniswap V2 Pair 컨트랙트의 LP 토큰에는 `permit` 구현이 있고, Router02에는 `removeLiquidityWithPermit` 함수가 있다. 이 함수는 서명을 통해 라우터에 LP 토큰 allowance를 설정한 뒤, 같은 호출 흐름에서 유동성을 제거한다. 따라서 사용자는 별도의 LP 토큰 승인 트랜잭션 없이 인출을 진행할 수 있다. Uniswap V2는 이더리움 메인넷에 배포되어 있으며, 공식 배포 문서와 소스 코드에서 해당 경로를 확인할 수 있다. [Uniswap V2 메인넷 배포 주소](https://developers.uniswap.org/docs/protocols/v2/deployments), [UniswapV2Pair permit 소스](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol), [Router02 removeLiquidityWithPermit 소스](https://github.com/Uniswap/v2-periphery/blob/master/contracts/UniswapV2Router02.sol)

## 적용 범위와 보안 주의점

모든 ERC-20 토큰이 ERC-2612의 `permit`을 지원하는 것은 아니다. 지갑이나 디앱은 컨트랙트가 지원하는 인터페이스를 확인하고, 지원하지 않는 경우 기존 `approve` 흐름으로 전환할 수 있어야 한다. 이름이 “permit”인 다른 구현은 `value`, `deadline` 등 세부 규칙이 다를 수 있으므로, 함수 이름만 같다고 EIP-2612와 호환된다고 가정하면 안 된다.

서명 요청은 승인 트랜잭션이 아니더라도 실제 토큰 사용 권한을 만들 수 있다. 서명 전에 도메인, 승인 대상, 허용량, 만료 시각을 확인해야 한다. 유효기간이 짧으면 오래된 서명이 뒤늦게 제출될 가능성을 줄일 수 있다. EIP-2612는 기존 ERC-20 승인 변경 경쟁 조건도 그대로 적용된다고 명시한다. [EIP-2612 보안 고려사항](https://eips.ethereum.org/EIPS/eip-2612#security-considerations)

## 정리

ERC-2612는 ERC-20의 승인 구조를 바꾸지 않고, 서명 기반 `permit`을 추가해 사용 흐름을 줄인다. 이는 디앱이 서명과 작업을 묶는 데 유용하지만, 가스를 없애는 기능은 아니며 토큰별 지원 여부도 다르다. permit 서명을 받을 때에는 이를 단순 로그인이나 일반 메시지 서명으로 오해하지 말고, 승인 권한을 만드는 서명인지 확인해야 한다.

## 참고 자료

- [EIP-2612: Permit Extension for EIP-20 Signed Approvals](https://eips.ethereum.org/EIPS/eip-2612)
- [EIP-712: Typed structured data hashing and signing](https://eips.ethereum.org/EIPS/eip-712)
- [Uniswap V2 deployments](https://developers.uniswap.org/docs/protocols/v2/deployments)
- [Uniswap V2 Pair source code](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)
- [Uniswap V2 Router02 source code](https://github.com/Uniswap/v2-periphery/blob/master/contracts/UniswapV2Router02.sol)
